"""
Utility Module for MySQL Data Uploader Web App
Handles file loading (CSV/Excel), encoding detection, data cleaning,
duplicate segregation logic, and config management.
"""

import os
import json
import io
import pandas as pd
from typing import Tuple, List, Dict, Set, Any, Optional

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

def load_saved_config() -> Dict[str, Any]:
    """
    Loads DB connection configuration with multi-tier cloud support:
    Tier 1: Streamlit Cloud Secrets (st.secrets["mysql"])
    Tier 2: Environment variables (MYSQL_HOST, MYSQL_PORT, etc.)
    Tier 3: Local config.json
    Tier 4: Default localhost values
    """
    default_config = {
        "host": "localhost",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": "",
        "remember": False
    }

    # Tier 3: Local config.json
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                default_config.update(data)
        except Exception:
            pass

    # Tier 2: Environment Variables (e.g. Docker, Railway, Render, AWS)
    if os.environ.get("MYSQL_HOST"):
        default_config["host"] = os.environ.get("MYSQL_HOST")
    if os.environ.get("MYSQL_PORT"):
        try:
            default_config["port"] = int(os.environ.get("MYSQL_PORT"))
        except ValueError:
            pass
    if os.environ.get("MYSQL_USER"):
        default_config["user"] = os.environ.get("MYSQL_USER")
    if os.environ.get("MYSQL_PASSWORD") is not None:
        default_config["password"] = os.environ.get("MYSQL_PASSWORD")
    if os.environ.get("MYSQL_DATABASE"):
        default_config["database"] = os.environ.get("MYSQL_DATABASE")

    # Tier 1: Streamlit Cloud Secrets (st.secrets["mysql"])
    try:
        import streamlit as st
        if hasattr(st, "secrets") and "mysql" in st.secrets:
            sec = st.secrets["mysql"]
            if "host" in sec: default_config["host"] = str(sec["host"])
            if "port" in sec: default_config["port"] = int(sec["port"])
            if "user" in sec: default_config["user"] = str(sec["user"])
            if "password" in sec: default_config["password"] = str(sec["password"])
            if "database" in sec: default_config["database"] = str(sec["database"])
    except Exception:
        pass

    return default_config

def save_config(config: Dict[str, Any]):
    """Saves DB connection configuration."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
    except Exception:
        pass

def load_file_data(file_source, selected_sheet: Optional[str] = None) -> Tuple[Optional[pd.DataFrame], Optional[List[str]], Optional[str]]:
    """
    Parses CSV or Excel file with maximum performance.
    Uses 'calamine' engine for Excel (.xlsx) for 10x speedup on large files (30MB+ / 400k+ rows).
    Accepts either a Streamlit UploadedFile object or a local file path string.
    """
    if file_source is None:
        return None, None, None

    # Determine filename and path/buffer
    if isinstance(file_source, str):
        filepath = file_source.strip().strip('"').strip("'")
        if not os.path.exists(filepath):
            return None, None, f"File does not exist at path: {filepath}"
        filename = os.path.basename(filepath).lower()
        file_input = filepath
    else:
        filename = file_source.name.lower()
        file_input = io.BytesIO(file_source.getvalue() if hasattr(file_source, 'getvalue') else file_source.read())

    try:
        # Excel File (.xlsx, .xls)
        if filename.endswith(('.xlsx', '.xls')):
            # Try ultra-fast calamine engine first
            try:
                import python_calamine
                xl = pd.ExcelFile(file_input, engine='calamine')
            except Exception:
                xl = pd.ExcelFile(file_input)

            sheet_names = xl.sheet_names
            target_sheet = selected_sheet if selected_sheet in sheet_names else sheet_names[0]
            
            try:
                df = xl.parse(target_sheet)
            except Exception:
                df = pd.read_excel(file_input, sheet_name=target_sheet)

            df.columns = [str(c).strip() for c in df.columns]
            return df, sheet_names, None

        # CSV File
        elif filename.endswith('.csv'):
            if isinstance(file_input, str):
                file_bytes = open(file_input, 'rb').read()
            else:
                file_bytes = file_input.getvalue() if hasattr(file_input, 'getvalue') else file_input.read()

            encodings_to_try = ['utf-8', 'utf-8-sig', 'cp1252', 'latin1']
            delimiters_to_try = [',', ';', '\t', '|']
            
            df = None
            for enc in encodings_to_try:
                for sep in delimiters_to_try:
                    try:
                        temp_df = pd.read_csv(io.BytesIO(file_bytes), encoding=enc, sep=sep)
                        if len(temp_df.columns) > 1 or (len(temp_df) > 0 and len(temp_df.columns) == 1):
                            df = temp_df
                            break
                    except Exception:
                        continue
                if df is not None:
                    break

            if df is None:
                df = pd.read_csv(io.BytesIO(file_bytes), encoding='utf-8', on_bad_lines='skip')

            df.columns = [str(c).strip() for c in df.columns]
            return df, None, None

        else:
            return None, None, f"Unsupported file extension: {filename}. Please upload .csv or .xlsx"

    except Exception as e:
        return None, None, f"Error reading file: {str(e)}"

# Alias for backward compatibility
load_uploaded_file = load_file_data

def build_composite_series(df: pd.DataFrame, key_cols: List[str], column_mapping: Optional[Dict[str, str]] = None) -> pd.Series:
    """
    Builds an ultra-fast normalized composite string Series for duplicate detection.
    Normalizes floats (e.g. '1.0' -> '1', '7.0' -> '7'), strips whitespace, and converts to uppercase
    so that slight formatting differences between Excel and MySQL never cause false mismatches.
    """
    if column_mapping:
        df_cols = [column_mapping.get(c, c) for c in key_cols if column_mapping.get(c, c) in df.columns]
    else:
        df_cols = [c for c in key_cols if c in df.columns]

    if not df_cols:
        return pd.Series('', index=df.index)

    def clean_col(s):
        s_str = s.fillna('').astype(str).str.strip().str.upper()
        # Normalize trailing .0 in numbers (e.g. Day 7.0 -> 7, Qty 1.0 -> 1)
        s_str = s_str.str.replace(r'\.0$', '', regex=True)
        return s_str

    combined = clean_col(df[df_cols[0]])
    for col in df_cols[1:]:
        combined = combined + '||' + clean_col(df[col])
    return combined

def auto_detect_unique_keys(
    table_schema: List[Dict[str, Any]],
    column_mapping: Dict[str, str],
    df: Optional[pd.DataFrame] = None
) -> List[str]:
    """
    Automatically detects the best unique key column(s) for duplicate checking.
    Priority 1: Table Primary Key or Unique Index (PRI / UNI)
    Priority 2: Composite Natural Key for retail / invoices / sales transactions (e.g. document_num + part_num + consignee + day + month_year)
    Priority 3: Single common unique identifier names (id, code, email, phone, number, etc.)
    Priority 4: Columns with 100% unique non-null values in the uploaded file
    Priority 5: Fallback to first mapped column
    """
    mapped_table_cols = list(column_mapping.keys())
    if not mapped_table_cols:
        return []

    # Priority 1: Check MySQL table schema for Primary Key or Unique Key
    schema_map = {c['name']: c for c in table_schema}
    pk_uni_cols = [
        c for c in mapped_table_cols 
        if c in schema_map and (schema_map[c].get('is_primary') or schema_map[c].get('is_unique'))
    ]
    if pk_uni_cols:
        return pk_uni_cols

    # Priority 2: Check for transaction/sales composite key patterns (document_num + part_num + etc.)
    doc_cols = [c for c in mapped_table_cols if any(k in c.lower() for k in ['document_num', 'invoice_no', 'bill_no', 'order_num', 'voucher_no'])]
    part_cols = [c for c in mapped_table_cols if any(k in c.lower() for k in ['part_num', 'part_no', 'item_code', 'product_id', 'sku'])]
    if doc_cols and part_cols:
        composite = [doc_cols[0], part_cols[0]]
        # Add consignee / dealer if present
        for c in mapped_table_cols:
            if any(k in c.lower() for k in ['consignee', 'dealer_code', 'cons_party_code', 'customer']) and c not in composite:
                composite.append(c)
                break
        # Add day if present
        for c in mapped_table_cols:
            if c.lower() in ('day', 'sale_day', 'trans_day') and c not in composite:
                composite.append(c)
                break
        # Add month_year if present
        for c in mapped_table_cols:
            if any(k in c.lower() for k in ['month_year', 'period', 'sale_date', 'date']) and c not in composite:
                composite.append(c)
                break
        return composite

    # Priority 3: Match common ID/unique patterns (case-insensitive)
    common_patterns = [
        'id', 'emp_id', 'employee_id', 'user_id', 'cust_id', 'customer_id',
        'email', 'phone', 'mobile', 'code', 'emp_code', 'roll_no', 'rollno',
        'registration_no', 'reg_no', 'account_no', 'order_id', 'invoice_no',
        'bill_no', 'uuid', 'pan', 'aadhaar', 'username', 'sku'
    ]
    
    for pat in common_patterns:
        for col in mapped_table_cols:
            col_lower = col.lower().strip()
            if col_lower == pat or col_lower.endswith(f"_{pat}") or col_lower.endswith(f"{pat}"):
                return [col]

    # Priority 4: Check uniqueness in DataFrame
    if df is not None and not df.empty:
        for tbl_col in mapped_table_cols:
            df_col = column_mapping.get(tbl_col)
            if df_col and df_col in df.columns:
                series = df[df_col].dropna()
                if len(series) > 0 and series.is_unique:
                    return [tbl_col]

    # Priority 5: Fallback to the first mapped column
    return [mapped_table_cols[0]]

def segregate_duplicates(
    df: pd.DataFrame,
    column_mapping: Dict[str, str], # {table_col: df_col}
    selected_unique_table_cols: List[str],
    existing_db_keys: Set[Any],
    dedup_within_file: bool = True
) -> Dict[str, Any]:
    """
    Vectorized, ultra-fast segregation of uploaded DataFrame into:
    1. new_df: Rows not present in MySQL and not duplicated within file.
    2. db_duplicates_df: Rows matching keys already existing in the MySQL table.
    3. file_internal_duplicates_df: Rows repeated within the file itself.
    """
    total_rows = len(df)
    if total_rows == 0 or not selected_unique_table_cols:
        return {
            'total_rows': total_rows,
            'new_count': total_rows,
            'db_dup_count': 0,
            'file_dup_count': 0,
            'new_df': df.copy(),
            'db_duplicates_df': pd.DataFrame(columns=df.columns),
            'file_duplicates_df': pd.DataFrame(columns=df.columns)
        }

    # Find the corresponding DataFrame columns for the selected unique table columns
    df_key_cols = [column_mapping[tc] for tc in selected_unique_table_cols if tc in column_mapping]

    if not df_key_cols or len(df_key_cols) != len(selected_unique_table_cols):
        return {
            'total_rows': total_rows,
            'new_count': total_rows,
            'db_dup_count': 0,
            'file_dup_count': 0,
            'new_df': df.copy(),
            'db_duplicates_df': pd.DataFrame(columns=df.columns),
            'file_duplicates_df': pd.DataFrame(columns=df.columns)
        }

    # Step 1: High-speed vectorized internal duplicate detection in file
    working_df = df.copy()
    if dedup_within_file:
        file_dup_mask = working_df.duplicated(subset=df_key_cols, keep='first')
        file_duplicates_df = working_df[file_dup_mask].copy()
        working_df_unique = working_df[~file_dup_mask].copy()
    else:
        file_dup_mask = pd.Series(False, index=working_df.index)
        file_duplicates_df = pd.DataFrame(columns=df.columns)
        working_df_unique = working_df.copy()

    # Step 2: High-speed vectorized comparison against MySQL keys
    if working_df_unique.empty:
        return {
            'total_rows': total_rows,
            'new_count': 0,
            'db_dup_count': 0,
            'file_dup_count': len(file_duplicates_df),
            'new_df': pd.DataFrame(columns=df.columns),
            'db_duplicates_df': pd.DataFrame(columns=df.columns),
            'file_duplicates_df': file_duplicates_df
        }

    # Normalized composite string series matching db_helper
    key_series = build_composite_series(working_df_unique, selected_unique_table_cols, column_mapping)
    is_db_dup = key_series.isin(existing_db_keys)

    db_duplicates_df = working_df_unique[is_db_dup].copy()
    new_df = working_df_unique[~is_db_dup].copy()

    return {
        'total_rows': total_rows,
        'new_count': len(new_df),
        'db_dup_count': len(db_duplicates_df),
        'file_dup_count': len(file_duplicates_df),
        'new_df': new_df,
        'db_duplicates_df': db_duplicates_df,
        'file_duplicates_df': file_duplicates_df
    }

def convert_df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Exports DataFrame to CSV encoded in UTF-8 bytes."""
    return df.to_csv(index=False).encode('utf-8')

def convert_df_to_excel_bytes(df: pd.DataFrame) -> bytes:
    """Exports DataFrame to Excel xlsx bytes."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Data')
    return output.getvalue()
