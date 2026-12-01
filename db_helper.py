"""
Database Helper Module for MySQL Data Uploader Web App
Handles MySQL connection, schema introspection, duplicate checking, and batch insertions.
"""

import pymysql
import pandas as pd
import numpy as np
from typing import List, Dict, Tuple, Set, Any, Optional

def get_connection(host: str, port: int, user: str, password: str, database: Optional[str] = None):
    """Establishes and returns a PyMySQL connection with dict cursor."""
    return pymysql.connect(
        host=host.strip(),
        port=int(port),
        user=user.strip(),
        password=password,
        database=database.strip() if database else None,
        charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
        autocommit=False
    )

def test_connection(host: str, port: int, user: str, password: str, database: Optional[str] = None) -> Tuple[bool, str, str]:
    """
    Tests MySQL connection.
    Returns: (success: bool, message: str, server_version: str)
    """
    try:
        conn = get_connection(host, port, user, password, database)
        with conn.cursor() as cursor:
            cursor.execute("SELECT VERSION() AS ver, DATABASE() AS cur_db;")
            row = cursor.fetchone()
            ver = row.get('ver', 'Unknown')
            cur_db = row.get('cur_db', database or 'None')
        conn.close()
        return True, f"Connected successfully! Server: MySQL {ver} | Active DB: {cur_db}", ver
    except pymysql.MySQLError as e:
        err_code, err_msg = e.args if len(e.args) >= 2 else ('Error', str(e))
        return False, f"Connection Failed [{err_code}]: {err_msg}", ""
    except Exception as e:
        return False, f"Unexpected error: {str(e)}", ""

def list_databases(host: str, port: int, user: str, password: str) -> List[str]:
    """Lists all available databases for the user, excluding system schemas."""
    system_dbs = {'information_schema', 'mysql', 'performance_schema', 'sys'}
    conn = get_connection(host, port, user, password)
    try:
        with conn.cursor() as cursor:
            cursor.execute("SHOW DATABASES;")
            rows = cursor.fetchall()
            dbs = [r['Database'] for r in rows if r['Database'] not in system_dbs]
            return sorted(dbs)
    finally:
        conn.close()

def list_tables(host: str, port: int, user: str, password: str, database: str) -> List[str]:
    """Lists all tables in the specified database."""
    if not database:
        return []
    conn = get_connection(host, port, user, password, database)
    try:
        with conn.cursor() as cursor:
            cursor.execute("SHOW TABLES;")
            rows = cursor.fetchall()
            key_name = f"Tables_in_{database}"
            tables = []
            for r in rows:
                if key_name in r:
                    tables.append(r[key_name])
                else:
                    tables.append(list(r.values())[0])
            return sorted(tables)
    finally:
        conn.close()

def get_table_schema(host: str, port: int, user: str, password: str, database: str, table: str) -> List[Dict[str, Any]]:
    """
    Returns column metadata:
    name, type, nullable, key (PRI, UNI, MUL), default, extra (e.g. auto_increment)
    """
    conn = get_connection(host, port, user, password, database)
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"DESCRIBE `{table}`;")
            rows = cursor.fetchall()
            schema = []
            for r in rows:
                schema.append({
                    'name': r['Field'],
                    'type': r['Type'],
                    'nullable': r['Null'] == 'YES',
                    'key': r['Key'],
                    'default': r['Default'],
                    'extra': r['Extra'],
                    'is_auto_increment': 'auto_increment' in r['Extra'].lower(),
                    'is_primary': r['Key'] == 'PRI',
                    'is_unique': r['Key'] in ('PRI', 'UNI')
                })
            return schema
    finally:
        conn.close()

def get_table_row_count(host: str, port: int, user: str, password: str, database: str, table: str) -> int:
    """Returns exact current row count of a table."""
    conn = get_connection(host, port, user, password, database)
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) AS cnt FROM `{table}`;")
            res = cursor.fetchone()
            return res['cnt'] if res else 0
    finally:
        conn.close()

def fetch_existing_keys(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    table: str,
    key_cols: List[str],
    candidate_values: Optional[List[Any]] = None,
    partition_filter: Optional[Dict[str, List[Any]]] = None
) -> Set[Any]:
    """
    High-performance retrieval of existing keys from MySQL.
    Optimized for multi-million row tables:
    - If partition_filter is given (e.g. {'month_year': ['Sep 2026', 'Oct 2026']}),
      adds indexed WHERE filter to avoid scanning the entire multi-million row table.
    - If multiple key_cols are given, returns normalized composite string keys:
      'VAL1||VAL2||VAL3' matching utils.build_composite_series.
    """
    conn = get_connection(host, port, user, password, database)
    try:
        existing_keys = set()
        escaped_cols = ", ".join([f"`{col}`" for col in key_cols])
        is_single = len(key_cols) == 1

        def normalize_val(v):
            if v is None:
                return ''
            s = str(v).strip().upper()
            if s.endswith('.0'):
                s = s[:-2]
            return s

        where_clauses = []
        where_params = []

        # Add partition filtering if applicable (e.g. month_year or fiscal_year)
        if partition_filter:
            for p_col, p_vals in partition_filter.items():
                if p_vals:
                    ph = ", ".join(["%s"] * len(p_vals))
                    where_clauses.append(f"`{p_col}` IN ({ph})")
                    where_params.extend([str(v).strip() for v in p_vals])

        where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        with conn.cursor() as cursor:
            # Check table count
            cursor.execute(f"SELECT COUNT(*) AS cnt FROM `{table}`{where_sql};", where_params)
            target_count = cursor.fetchone()['cnt']

            # If filtered row count is reasonable (<= 500,000) or candidate_values is broad:
            if target_count <= 500000 or candidate_values is None or len(candidate_values) > 5000:
                query = f"SELECT {escaped_cols} FROM `{table}`{where_sql};"
                cursor.execute(query, where_params)
                rows = cursor.fetchall()
                for r in rows:
                    if is_single:
                        existing_keys.add(normalize_val(r[key_cols[0]]))
                    else:
                        composite_key = "||".join(normalize_val(r[c]) for c in key_cols)
                        existing_keys.add(composite_key)
            else:
                # Query in batches of 1,000 candidates
                batch_size = 1000
                col_name = key_cols[0]
                for i in range(0, len(candidate_values), batch_size):
                    chunk = candidate_values[i:i + batch_size]
                    if not chunk:
                        continue
                    
                    if is_single:
                        ph = ", ".join(["%s"] * len(chunk))
                        extra_where = f" AND {where_sql[7:]}" if where_clauses else ""
                        query = f"SELECT `{col_name}` FROM `{table}` WHERE `{col_name}` IN ({ph}){extra_where};"
                        params = list(chunk) + where_params
                        cursor.execute(query, params)
                        for r in cursor.fetchall():
                            existing_keys.add(normalize_val(r[col_name]))
                    else:
                        row_ph = f"({', '.join(['%s'] * len(key_cols))})"
                        in_clause = ", ".join([row_ph] * len(chunk))
                        flat_params = [item for sub in chunk for item in sub] + where_params
                        extra_where = f" AND {where_sql[7:]}" if where_clauses else ""
                        query = f"SELECT {escaped_cols} FROM `{table}` WHERE ({escaped_cols}) IN ({in_clause}){extra_where};"
                        cursor.execute(query, flat_params)
                        for r in cursor.fetchall():
                            composite_key = "||".join(normalize_val(r[c]) for c in key_cols)
                            existing_keys.add(composite_key)

        return existing_keys
    finally:
        conn.close()

def batch_insert_records(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    table: str,
    df: pd.DataFrame,
    column_mapping: Dict[str, str], # {table_col: df_col}
    mode: str = 'skip',             # 'skip' or 'update'
    unique_cols: Optional[List[str]] = None,
    batch_size: int = 1000,
    progress_callback = None
) -> Dict[str, Any]:
    """
    Performs optimized batch insert / upsert into MySQL table.
    
    Parameters:
    - column_mapping: dict mapping target MySQL table column to DataFrame column name.
    - mode: 'skip' uses INSERT IGNORE or pre-filtered INSERT.
            'update' uses ON DUPLICATE KEY UPDATE.
    - progress_callback: callable(current_rows_done, total_rows)
    """
    if df.empty:
        return {'status': 'success', 'inserted': 0, 'updated': 0, 'skipped': 0, 'errors': []}

    target_cols = list(column_mapping.keys())
    escaped_target_cols = [f"`{c}`" for c in target_cols]
    col_clause = ", ".join(escaped_target_cols)
    val_placeholders = ", ".join(["%s"] * len(target_cols))

    # Build SQL Statement based on mode
    if mode == 'update':
        # ON DUPLICATE KEY UPDATE
        # update all mapped columns that are NOT unique keys
        update_cols = [c for c in target_cols if not unique_cols or c not in unique_cols]
        if update_cols:
            update_clause = ", ".join([f"`{c}`=VALUES(`{c}`)" for c in update_cols])
            sql = f"INSERT INTO `{table}` ({col_clause}) VALUES ({val_placeholders}) ON DUPLICATE KEY UPDATE {update_clause};"
        else:
            sql = f"INSERT IGNORE INTO `{table}` ({col_clause}) VALUES ({val_placeholders});"
    else:
        # Skip duplicate mode
        sql = f"INSERT IGNORE INTO `{table}` ({col_clause}) VALUES ({val_placeholders});"

    # High-speed vectorized data matrix preparation
    clean_df = pd.DataFrame()
    for tbl_col, df_col in column_mapping.items():
        s = df[df_col]
        # Fast null mask (replaces NaN, NaT, None, and null string representations with None)
        mask_null = s.isna() | s.astype(str).str.strip().isin(['nan', 'NaT', '<NA>', 'None', 'NULL'])
        clean_df[tbl_col] = s.where(~mask_null, None)

    # itertuples is 50-100x faster than to_dict('records')
    data_tuples = list(clean_df[target_cols].itertuples(index=False, name=None))

    total_records = len(data_tuples)
    rows_affected_total = 0
    errors = []

    conn = get_connection(host, port, user, password, database)
    try:
        with conn.cursor() as cursor:
            for i in range(0, total_records, batch_size):
                batch = data_tuples[i:i + batch_size]
                try:
                    affected = cursor.executemany(sql, batch)
                    conn.commit()
                    rows_affected_total += (affected or 0)
                except pymysql.MySQLError as e:
                    conn.rollback()
                    errors.append(f"Batch {i//batch_size + 1} Error: {str(e)}")
                
                if progress_callback:
                    progress_callback(min(i + batch_size, total_records), total_records)
                    
        return {
            'status': 'success' if not errors else 'partial_success',
            'rows_affected': rows_affected_total,
            'total_submitted': total_records,
            'errors': errors
        }
    except Exception as e:
        conn.rollback()
        return {'status': 'error', 'rows_affected': 0, 'total_submitted': total_records, 'errors': [str(e)]}
    finally:
        conn.close()

def create_table_from_df(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    table_name: str,
    df: pd.DataFrame,
    primary_key: Optional[str] = None
) -> Tuple[bool, str]:
    """
    Creates a new MySQL table with inferred column types from a DataFrame.
    """
    def infer_sql_type(series: pd.Series) -> str:
        s_clean = series.dropna()
        if s_clean.empty:
            return "VARCHAR(255)"
        
        dtype = str(series.dtype).lower()
        if 'int' in dtype:
            return "BIGINT"
        elif 'float' in dtype:
            return "DOUBLE"
        elif 'bool' in dtype:
            return "TINYINT(1)"
        elif 'datetime' in dtype:
            return "DATETIME"
        
        # Check string length
        max_len = s_clean.astype(str).map(len).max() if not s_clean.empty else 0
        if max_len > 255:
            return "TEXT"
        elif max_len > 50:
            return "VARCHAR(255)"
        else:
            return "VARCHAR(100)"

    col_defs = []
    for col in df.columns:
        clean_col = col.strip().replace(" ", "_").replace("-", "_")
        sql_type = infer_sql_type(df[col])
        is_pk = (col == primary_key) or (clean_col == primary_key)
        pk_clause = " PRIMARY KEY" if is_pk else ""
        col_defs.append(f"`{clean_col}` {sql_type}{pk_clause}")

    table_clean = table_name.strip().replace(" ", "_")
    create_sql = f"CREATE TABLE IF NOT EXISTS `{table_clean}` (\n  " + ",\n  ".join(col_defs) + "\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"

    conn = get_connection(host, port, user, password, database)
    try:
        with conn.cursor() as cursor:
            cursor.execute(create_sql)
            conn.commit()
        return True, f"Table `{table_clean}` created successfully!"
    except pymysql.MySQLError as e:
        return False, f"Failed to create table: {str(e)}"
    finally:
        conn.close()

def fetch_table_sample(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    table: str,
    limit: int = 100
) -> pd.DataFrame:
    """Fetches latest sample rows from MySQL table as a DataFrame."""
    conn = get_connection(host, port, user, password, database)
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"SELECT * FROM `{table}` LIMIT {int(limit)};")
            rows = cursor.fetchall()
            if not rows:
                # Return empty df with table columns
                cursor.execute(f"DESCRIBE `{table}`;")
                cols = [r['Field'] for r in cursor.fetchall()]
                return pd.DataFrame(columns=cols)
            return pd.DataFrame(rows)
    finally:
        conn.close()
