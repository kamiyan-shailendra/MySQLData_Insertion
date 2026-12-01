"""
MySQL Data Uploader & Deduplicator Web Application
Allows users to upload CSV/Excel files into MySQL with automatic duplicate checking,
pre-upload inspection, column mapping, and batch insertion.
"""

import streamlit as st
import pandas as pd
import numpy as np
import time
import os

from db_helper import (
    test_connection,
    list_databases,
    list_tables,
    get_table_schema,
    get_table_row_count,
    fetch_existing_keys,
    batch_insert_records,
    create_table_from_df,
    fetch_table_sample
)
from utils import (
    load_saved_config,
    save_config,
    load_uploaded_file,
    auto_detect_unique_keys,
    segregate_duplicates,
    convert_df_to_csv_bytes,
    convert_df_to_excel_bytes
)

# Set page configuration
st.set_page_config(
    page_title="MySQL Data Uploader & Deduplicator",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem;
        font-weight: 700;
        color: #1E3A8A;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        font-size: 1.05rem;
        color: #4B5563;
        margin-bottom: 1.5rem;
    }
    .metric-card {
        background-color: #F8FAFC;
        border-radius: 10px;
        padding: 15px;
        border-left: 5px solid #3B82F6;
        box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    }
    .card-title {
        font-size: 0.9rem;
        color: #64748B;
        font-weight: 600;
    }
    .card-value {
        font-size: 1.8rem;
        font-weight: 700;
        color: #0F172A;
    }
    .success-badge {
        color: #059669;
        font-weight: 600;
    }
    .warning-badge {
        color: #D97706;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)

# -------------------------------------------------------------
# SIDEBAR: Database Connection Configuration
# -------------------------------------------------------------
saved_cfg = load_saved_config()

with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/5968/5968313.png", width=50)
    st.title("MySQL Connection")
    st.caption("डेटाबेस कनेक्शन सेटिंग्स")

    db_host = st.text_input("Host", value=saved_cfg.get("host", "localhost"))
    db_port = st.number_input("Port", value=int(saved_cfg.get("port", 3306)), step=1)
    db_user = st.text_input("Username", value=saved_cfg.get("user", "root"))
    db_password = st.text_input("Password", value=saved_cfg.get("password", ""), type="password")

    remember_me = st.checkbox("Save credentials for next time", value=saved_cfg.get("remember", False))

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        test_conn_btn = st.button("🔌 Test Connect", use_container_width=True)
    with col_btn2:
        refresh_btn = st.button("🔄 Refresh", use_container_width=True)

    if remember_me:
        save_config({
            "host": db_host,
            "port": db_port,
            "user": db_user,
            "password": db_password,
            "database": saved_cfg.get("database", ""),
            "remember": True
        })

    # Test Connection Trigger
    if test_conn_btn:
        with st.spinner("Connecting to MySQL..."):
            ok, msg, ver = test_connection(db_host, db_port, db_user, db_password)
            if ok:
                st.success(f"✅ {msg}")
            else:
                st.error(f"❌ {msg}")

    # Database Selection
    available_dbs = []
    try:
        available_dbs = list_databases(db_host, db_port, db_user, db_password)
    except Exception:
        pass

    if available_dbs:
        default_db_idx = 0
        if saved_cfg.get("database") in available_dbs:
            default_db_idx = available_dbs.index(saved_cfg.get("database"))
        selected_db = st.selectbox("Select Database", options=available_dbs, index=default_db_idx)
    else:
        selected_db = st.text_input("Database Name", value=saved_cfg.get("database", ""))

    # Table Selection
    available_tables = []
    if selected_db:
        try:
            available_tables = list_tables(db_host, db_port, db_user, db_password, selected_db)
        except Exception:
            pass

    st.markdown("---")
    st.subheader("Target Table")
    if available_tables:
        selected_table = st.selectbox("Select Target Table", options=available_tables)
    else:
        selected_table = st.text_input("Table Name", value="")
        if selected_db and not available_tables:
            st.info("ℹ️ No tables found in this database. You can create one in the 'Create Table' tab.")

    # Table Info Preview in Sidebar
    table_schema = []
    current_row_count = 0
    primary_keys = []
    if selected_db and selected_table:
        try:
            table_schema = get_table_schema(db_host, db_port, db_user, db_password, selected_db, selected_table)
            current_row_count = get_table_row_count(db_host, db_port, db_user, db_password, selected_db, selected_table)
            primary_keys = [c['name'] for c in table_schema if c['is_unique']]
            
            with st.expander("📋 Table Info & Schema", expanded=False):
                st.write(f"**Total Existing Rows:** `{current_row_count:,}`")
                if primary_keys:
                    st.write(f"**Unique / PK Column(s):** `{', '.join(primary_keys)}`")
                else:
                    st.write("**Unique / PK Column(s):** None defined in schema")
                
                cols_summary = [{"Field": c['name'], "Type": c['type'], "Key": c['key']} for c in table_schema]
                st.dataframe(pd.DataFrame(cols_summary), hide_index=True)
        except Exception as e:
            st.warning(f"Could not fetch table info: {e}")

# -------------------------------------------------------------
# MAIN APP TABS
# -------------------------------------------------------------
st.markdown('<div class="main-header">🚀 MySQL Data Uploader & Deduplicator</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">Upload CSV or Excel data with smart duplicate checking — purana data check hokar duplicate insert nahi hoga!</div>', unsafe_allow_html=True)

tab_upload, tab_view, tab_create, tab_guide = st.tabs([
    "📤 Upload & Deduplicate Data",
    "📊 Explore Database Table",
    "🛠️ Create New Table",
    "📖 User Guide (गाइड)"
])

# -------------------------------------------------------------
# TAB 1: UPLOAD & DEDUPLICATE
# -------------------------------------------------------------
with tab_upload:
    if not selected_db or not selected_table:
        st.warning("👈 Please select a **Database** and **Target Table** from the sidebar to begin.")
        st.stop()

    st.markdown("### Step 1: Upload or Select Your File (CSV or Excel)")
    
    upload_mode = st.radio(
        "Choose File Input Method:",
        options=["📂 Direct Local File Path (Recommended for Large Files > 10MB - Blazing Fast!)", "📤 Drag & Drop Upload File"],
        horizontal=True
    )

    df_raw = None
    file_err = None
    active_name = ""

    default_path = r"C:\Users\HP\Downloads\7b62050b-e415-48f3-aeb4-b0fc91998a7a.xlsx"

    if "Direct" in upload_mode:
        c_path1, c_path2 = st.columns([4, 1])
        with c_path1:
            entered_path = st.text_input(
                "Enter / Paste Full File Path on this PC:",
                value=default_path if os.path.exists(default_path) else "",
                placeholder="e.g. C:\\Users\\HP\\Downloads\\my_data.xlsx"
            )
        with c_path2:
            st.write("")
            st.write("")
            load_path_btn = st.button("⚡ Load File", type="primary", use_container_width=True)

        target_file_to_load = entered_path.strip().strip('"').strip("'") if (load_path_btn or ('loaded_path' in st.session_state and st.session_state['loaded_path'] == entered_path)) else None
        
        if load_path_btn and entered_path.strip():
            st.session_state['loaded_path'] = entered_path.strip().strip('"').strip("'")
            st.session_state['loaded_source'] = st.session_state['loaded_path']

        if 'loaded_source' in st.session_state and isinstance(st.session_state['loaded_source'], str):
            with st.spinner("⚡ Loading file with high-speed Calamine engine..."):
                df_raw, _, file_err = load_uploaded_file(st.session_state['loaded_source'])
                active_name = os.path.basename(st.session_state['loaded_source'])

    else:
        col_upload, col_sample = st.columns([3, 1])
        with col_upload:
            uploaded_file = st.file_uploader(
                "Choose a CSV or Excel file",
                type=["csv", "xlsx", "xls"],
                help="Supports UTF-8 CSV and Excel workbooks"
            )
        with col_sample:
            st.write("**Or Test with Sample Data:**")
            sample_path = os.path.join(os.path.dirname(__file__), "sample_data", "sample_employees.csv")
            load_sample = st.button("📁 Load Sample Employees CSV")

        if load_sample and os.path.exists(sample_path):
            df_raw, _, file_err = load_uploaded_file(sample_path)
            active_name = "sample_employees.csv"
        elif uploaded_file is not None:
            with st.spinner("⚡ Reading uploaded file with Calamine engine..."):
                df_raw, _, file_err = load_uploaded_file(uploaded_file)
                active_name = uploaded_file.name

    if file_err:
        st.error(f"❌ {file_err}")
        st.stop()

    if df_raw is None:
        st.info("👆 Please select or load a file above to continue.")
        st.stop()

    # Show Raw File Summary
    with st.expander(f"📄 Preview Loaded Data ({len(df_raw):,} rows, {len(df_raw.columns)} columns) — {active_name}", expanded=True):
        st.dataframe(df_raw.head(10), use_container_width=True)

    # ---------------------------------------------------------
    # Step 2: Column Mapping
    # ---------------------------------------------------------
    st.markdown("---")
    st.markdown("### Step 2: Column Mapping (फ़ाइल कॉलम्स को डेटाबेस से मैच करें)")
    st.caption("Map the columns from your uploaded file to the corresponding columns in your MySQL table.")

    db_columns = [c['name'] for c in table_schema]
    file_columns = list(df_raw.columns)

    mapping = {}
    mapping_cols_ui = st.columns(3)
    
    for idx, db_col_info in enumerate(table_schema):
        col_name = db_col_info['name']
        is_auto = db_col_info['is_auto_increment']
        
        # Best guess matching (case-insensitive & space/underscore insensitive)
        default_file_col = None
        for fc in file_columns:
            if fc.lower().replace("_", "").replace(" ", "") == col_name.lower().replace("_", "").replace(" ", ""):
                default_file_col = fc
                break

        options = ["-- Skip / Do Not Insert --"] + file_columns
        def_idx = (options.index(default_file_col)) if default_file_col in options else 0

        # If it's an auto-increment column and not explicitly in file, default to Skip
        if is_auto and default_file_col is None:
            def_idx = 0

        with mapping_cols_ui[idx % 3]:
            label = f"`{col_name}` ({db_col_info['type']})"
            if is_auto:
                label += " ⚡ [Auto-Inc]"
            if db_col_info['is_primary']:
                label += " 🔑 [PK]"
            
            selected_option = st.selectbox(label, options=options, index=def_idx, key=f"map_{col_name}")
            if selected_option != "-- Skip / Do Not Insert --":
                mapping[col_name] = selected_option

    if not mapping:
        st.error("⚠️ Please map at least one column to insert into MySQL.")
        st.stop()

    # ---------------------------------------------------------
    # Step 3: Smart Composite Key & Partition-Aware Deduplication
    # ---------------------------------------------------------
    st.markdown("---")
    st.markdown("### Step 3: ⚡ Smart Composite Key Deduplication (कॉन्कैट की डुप्लीकेट रोकथाम)")

    # 100% Auto-detect composite natural key from MySQL schema and column patterns
    auto_unique_cols = auto_detect_unique_keys(table_schema, mapping, df_raw)

    # Detect partition values (e.g. month_year or fiscal_year in file) to narrow multi-million DB scan
    auto_partition_filter = {}
    partition_note = ""
    for p_cand in ['month_year', 'fiscal_year']:
        if p_cand in mapping and mapping[p_cand] in df_raw.columns:
            p_vals = df_raw[mapping[p_cand]].dropna().astype(str).unique().tolist()
            if p_vals:
                auto_partition_filter[p_cand] = p_vals
                partition_note = f" (Scans only target periods: {', '.join(p_vals[:5])} to avoid 5.5M row lag)"
                break

    col_auto_box, col_custom_exp = st.columns([3, 2])
    with col_auto_box:
        st.success(f"""
        🛡️ **Smart Composite Key Active (कॉन्कैट की सक्रिय):**
        - **Concatenated Columns:** `{', '.join(auto_unique_cols)}` *(Auto-Detected)*
        - **Scope Optimization:** `{partition_note if partition_note else 'Full Table Scan'}`
        - **Action:** Existing duplicate records in MySQL will be **automatically skipped**!
        """)

    with col_custom_exp:
        with st.expander("⚙️ Customize Concatenated Columns (Optional)", expanded=False):
            use_all_cols = st.checkbox("Concatenate ALL mapped columns for 100% full-row match", value=False)
            if use_all_cols:
                custom_unique_cols = list(mapping.keys())
            else:
                custom_unique_cols = st.multiselect(
                    "Select Columns to Concatenate:",
                    options=list(mapping.keys()),
                    default=auto_unique_cols,
                    key="override_uniq_cols"
                )
            custom_mode = st.radio(
                "Duplicate Mode:",
                options=["Skip Duplicates (स्किप करें)", "Update Existing Rows (अपडेट करें)"],
                index=0,
                key="override_dup_mode"
            )
            dedup_in_file = st.checkbox("Deduplicate in file first", value=True, key="override_dedup_file")
            batch_size = st.select_slider("Batch Size", options=[1000, 2500, 5000, 10000], value=5000, key="batch_slider")

    # Final settings
    selected_unique_cols = custom_unique_cols if 'custom_unique_cols' in locals() and custom_unique_cols else auto_unique_cols
    mode_code = 'update' if ('custom_mode' in locals() and "Update" in custom_mode) else 'skip'
    dedup_file_flag = dedup_in_file if 'dedup_in_file' in locals() else True
    insert_batch_size = batch_size if 'batch_size' in locals() else 5000

    # Fast segregation runner function with partition filtering
    def execute_fast_dedup(df_input, unique_cols_to_check):
        t0 = time.time()
        # 1. High-speed candidate value extraction (vectorized)
        df_mapped_key_cols = [mapping[tc] for tc in unique_cols_to_check if tc in mapping]
        if not df_mapped_key_cols:
            df_mapped_key_cols = [list(mapping.values())[0]]

        if len(df_mapped_key_cols) == 1:
            key_c = df_mapped_key_cols[0]
            candidates = df_input[key_c].dropna().astype(str).str.strip().unique().tolist()
        else:
            candidates = None # Will use partition filtered set query

        # 2. Fast query to MySQL with partition filter to skip 5.5M row scan
        existing_keys = fetch_existing_keys(
            db_host, db_port, db_user, db_password,
            selected_db, selected_table,
            key_cols=unique_cols_to_check,
            candidate_values=candidates,
            partition_filter=auto_partition_filter
        )

        # 3. Vectorized segregation using normalized composite strings
        res = segregate_duplicates(
            df=df_input,
            column_mapping=mapping,
            selected_unique_table_cols=unique_cols_to_check,
            existing_db_keys=existing_keys,
            dedup_within_file=dedup_file_flag
        )
        res['time_check'] = time.time() - t0
        return res

    # ---------------------------------------------------------
    # Step 4: 1-Click Fast Upload & Instant Execution
    # ---------------------------------------------------------
    st.markdown("---")
    st.markdown("### Step 4: 🚀 Fast Upload to MySQL")
    st.caption("Koi extra step karne ki zaroorat nahi hai — seedha 1-Click Fast Upload dabayein aur duplicate data automatic skip hokar clean data upload ho jayega!")

    btn_c1, btn_c2 = st.columns([2, 1])
    with btn_c1:
        start_fast_upload = st.button("⚡ 1-Click Fast Upload (Auto-Skip Duplicates)", type="primary", use_container_width=True)
    with btn_c2:
        run_preview = st.button("🔍 Quick Preview / Dry Run", use_container_width=True)

    # ---------------------------------------------------------
    # Handle 1-Click Fast Upload
    # ---------------------------------------------------------
    if start_fast_upload:
        with st.spinner("⚡ Checking duplicates and inserting clean data into MySQL at high speed..."):
            t_total_start = time.time()
            
            # Step A: Fast deduplication check
            seg_res = execute_fast_dedup(df_raw, selected_unique_cols)
            
            # Target records to insert
            target_df = seg_res['new_df'] if mode_code == 'skip' else pd.concat([seg_res['new_df'], seg_res['db_duplicates_df']])

            if target_df.empty:
                st.warning(f"⚠️ **Koi naya record insert nahi hua!** Sabhi `{seg_res['total_rows']:,}` records MySQL me pehle se maujood hain (duplicates).")
                if not seg_res['db_duplicates_df'].empty:
                    csv_b = convert_df_to_csv_bytes(seg_res['db_duplicates_df'])
                    st.download_button("📥 Download Skipped Duplicates (CSV)", data=csv_b, file_name=f"skipped_{selected_table}.csv", mime="text/csv")
            else:
                progress_bar = st.progress(0)
                status_box = st.empty()

                def on_progress(done, total):
                    pct = int((done / total) * 100)
                    progress_bar.progress(pct)
                    status_box.text(f"Inserting... {done:,} / {total:,} rows ({pct}%)")

                insert_res = batch_insert_records(
                    host=db_host,
                    port=db_port,
                    user=db_user,
                    password=db_password,
                    database=selected_db,
                    table=selected_table,
                    df=target_df,
                    column_mapping=mapping,
                    mode=mode_code,
                    unique_cols=selected_unique_cols,
                    batch_size=insert_batch_size,
                    progress_callback=on_progress
                )
                elapsed_total = time.time() - t_total_start
                progress_bar.progress(100)
                status_box.empty()

                if insert_res['status'] in ('success', 'partial_success'):
                    try:
                        new_total = get_table_row_count(db_host, db_port, db_user, db_password, selected_db, selected_table)
                    except Exception:
                        new_total = current_row_count + insert_res.get('rows_affected', 0)

                    total_skipped = seg_res['db_dup_count'] + seg_res['file_dup_count']

                    st.success(f"""
                    🎉 **Fast Upload Completed in `{elapsed_total:.2f} seconds`!**
                    - 🟢 **Fresh Records Inserted:** `{len(target_df):,}`
                    - 🟡 **Duplicate Records Skipped:** `{total_skipped:,}` (`{seg_res['db_dup_count']:,}` in MySQL + `{seg_res['file_dup_count']:,}` in file)
                    - 📊 **Current Total Rows in MySQL:** `{new_total:,}` (Pehle: `{current_row_count:,}`)
                    """)

                    if not seg_res['db_duplicates_df'].empty:
                        csv_b = convert_df_to_csv_bytes(seg_res['db_duplicates_df'])
                        st.download_button("📥 Download Skipped Duplicates (CSV)", data=csv_b, file_name=f"skipped_duplicates_{selected_table}.csv", mime="text/csv")
                else:
                    st.error(f"❌ Upload Error: {', '.join(insert_res.get('errors', []))}")

    # ---------------------------------------------------------
    # Handle Optional Quick Preview
    # ---------------------------------------------------------
    if run_preview:
        with st.spinner("⚡ Running fast duplicate analysis..."):
            seg_res = execute_fast_dedup(df_raw, selected_unique_cols)
            st.session_state['preview_res'] = seg_res

    if 'preview_res' in st.session_state:
        p_res = st.session_state['preview_res']
        st.markdown(f"#### 📊 Duplicate Analysis Result *(Analyzed in `{p_res.get('time_check', 0.05):.3f}s`)*")

        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.markdown(f"""
            <div class="metric-card">
                <div class="card-title">📄 TOTAL FILE ROWS</div>
                <div class="card-value">{p_res['total_rows']:,}</div>
            </div>
            """, unsafe_allow_html=True)
        with m2:
            st.markdown(f"""
            <div class="metric-card" style="border-left-color: #10B981;">
                <div class="card-title">🟢 READY TO INSERT (NEW)</div>
                <div class="card-value" style="color: #059669;">{p_res['new_count']:,}</div>
            </div>
            """, unsafe_allow_html=True)
        with m3:
            st.markdown(f"""
            <div class="metric-card" style="border-left-color: #F59E0B;">
                <div class="card-title">🟡 EXISTING DB DUPLICATES</div>
                <div class="card-value" style="color: #D97706;">{p_res['db_dup_count']:,}</div>
            </div>
            """, unsafe_allow_html=True)
        with m4:
            st.markdown(f"""
            <div class="metric-card" style="border-left-color: #EF4444;">
                <div class="card-title">🔴 FILE INTERNAL DUPLICATES</div>
                <div class="card-value" style="color: #DC2626;">{p_res['file_dup_count']:,}</div>
            </div>
            """, unsafe_allow_html=True)

        st.write("")
        t_new, t_db_dup, t_file_dup = st.tabs([
            f"🟢 New Records ({p_res['new_count']})",
            f"🟡 Existing Duplicates in MySQL ({p_res['db_dup_count']})",
            f"🔴 File Internal Duplicates ({p_res['file_dup_count']})"
        ])
        with t_new:
            if not p_res['new_df'].empty:
                st.dataframe(p_res['new_df'], use_container_width=True)
            else:
                st.info("No new records to insert. All rows are duplicates!")
        with t_db_dup:
            if not p_res['db_duplicates_df'].empty:
                st.warning(f"Found {len(p_res['db_duplicates_df'])} records that ALREADY EXIST in MySQL table `{selected_table}`.")
                st.dataframe(p_res['db_duplicates_df'], use_container_width=True)
                csv_b = convert_df_to_csv_bytes(p_res['db_duplicates_df'])
                st.download_button("📥 Download Skipped Duplicates (CSV)", data=csv_b, file_name=f"skipped_duplicates_{selected_table}.csv", mime="text/csv", key="prev_dl_btn")
            else:
                st.success("🎉 No database duplicates found! All rows are fresh.")
        with t_file_dup:
            if not p_res['file_duplicates_df'].empty:
                st.info(f"Found {len(p_res['file_duplicates_df'])} internal duplicates in file.")
                st.dataframe(p_res['file_duplicates_df'], use_container_width=True)
            else:
                st.success("No internal duplicates found in file.")

# -------------------------------------------------------------
# TAB 2: EXPLORE DATABASE TABLE
# -------------------------------------------------------------
with tab_view:
    st.markdown(f"### 📊 MySQL Table Explorer: `{selected_db}.{selected_table}`" if selected_db and selected_table else "### 📊 MySQL Table Explorer")
    
    if not selected_db or not selected_table:
        st.info("👈 Please select a database and table from the sidebar to inspect data.")
    else:
        v_col1, v_col2, v_col3 = st.columns([1, 1, 2])
        with v_col1:
            row_limit = st.selectbox("Rows Limit", options=[25, 50, 100, 250, 500, 1000], index=1)
        with v_col2:
            st.write("")
            st.write("")
            refresh_table = st.button("🔄 Refresh Data")
        
        try:
            sample_df = fetch_table_sample(db_host, db_port, db_user, db_password, selected_db, selected_table, limit=row_limit)
            total_cnt = get_table_row_count(db_host, db_port, db_user, db_password, selected_db, selected_table)
            
            st.write(f"Showing **{len(sample_df)}** of **{total_cnt:,}** total rows in `{selected_table}`.")
            st.dataframe(sample_df, use_container_width=True)

            # Export buttons
            exp_c1, exp_c2, _ = st.columns([1, 1, 2])
            with exp_c1:
                st.download_button(
                    "📥 Export as CSV",
                    data=convert_df_to_csv_bytes(sample_df),
                    file_name=f"{selected_table}_export.csv",
                    mime="text/csv"
                )
            with exp_c2:
                st.download_button(
                    "📥 Export as Excel",
                    data=convert_df_to_excel_bytes(sample_df),
                    file_name=f"{selected_table}_export.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
        except Exception as e:
            st.error(f"Error fetching table data: {e}")

# -------------------------------------------------------------
# TAB 3: CREATE NEW TABLE
# -------------------------------------------------------------
with tab_create:
    st.markdown("### 🛠️ Create New MySQL Table from CSV / Excel")
    st.caption("Agar aapke paas pehle se table nahi hai, to yahan se apni file upload karke automatic nayi table create kar sakte hain.")

    if not selected_db:
        st.warning("👈 Please select or enter a Database name in the sidebar first.")
    else:
        new_table_name = st.text_input("New Table Name (e.g. `employees_master`)", value="")
        
        c_file = st.file_uploader("Upload CSV / Excel to infer table columns", type=["csv", "xlsx", "xls"], key="create_tbl_uploader")
        
        if c_file:
            c_df, _, _ = load_uploaded_file(c_file)
            if c_df is not None:
                st.write("**Columns Detected from File:**")
                st.write(list(c_df.columns))
                
                pk_option = st.selectbox("Select Primary Key (Unique Column)", options=["-- None --"] + list(c_df.columns))
                pk_selected = None if pk_option == "-- None --" else pk_option

                create_btn = st.button("✨ Create Table in MySQL", type="primary")
                if create_btn:
                    if not new_table_name.strip():
                        st.error("Please enter a valid table name.")
                    else:
                        with st.spinner("Creating table in MySQL..."):
                            ok, msg = create_table_from_df(
                                db_host, db_port, db_user, db_password,
                                selected_db, new_table_name.strip(),
                                c_df, primary_key=pk_selected
                            )
                            if ok:
                                st.success(f"🎉 {msg}")
                                st.info("Ab aap sidebar me 'Refresh' button daba kar nayi table select kar sakte hain!")
                            else:
                                st.error(f"❌ {msg}")

# -------------------------------------------------------------
# TAB 4: USER GUIDE
# -------------------------------------------------------------
with tab_guide:
    st.markdown("""
    ### 📖 MySQL Data Uploader & Deduplication Guide (उपयोग निर्देश)
    
    Yeh web app aapko CSV ya Excel file ko MySQL server me upload/append karne me madad karta hai, aur ensure karta hai ki **koi bhi purana duplicate record dobara insert na ho**.

    ---
    
    #### 🚀 Kaise Use Karein? (Step-by-Step):
    1. **Sidebar Connection:**
       - Apna MySQL `Host` (jaise `localhost`), `Port` (jaise `3306`), `Username` (`root`), aur `Password` daalein.
       - `🔌 Test Connect` dabayein connection verify karne ke liye.
       - Database aur Target Table select karein.
    
    2. **Step 1: File Upload:**
       - Apni CSV ya Excel (`.xlsx`) file upload karein.
       - Agar check karna chahte hain to `Load Sample Employees CSV` button se sample file load karke test kar sakte hain.

    3. **Step 2: Column Mapping:**
       - App automatic aapki file ke columns ko MySQL table ke columns se match kar lega.
       - Agar auto-increment ID column hai, to use `Skip` par chhod sakte hain.

    4. **Step 3: Duplicate Check Rules (सब से महत्वपूर्ण):**
       - **Unique Key Column:** Wo column select karein jo har record ke liye unique hota hai (jaise `email`, `employee_id`, `phone_number`, ya table ka primary key).
       - **Duplicate Action:**
         - `Skip Duplicates`: Purane records ko chhod dega, sirf naye records insert honge.
         - `Update Existing Rows`: Agar record pehle se hai to nayi details ke sath update ho jayega.

    5. **Step 4: Pre-Upload Analysis & Preview:**
       - `🔍 Check & Analyze Duplicates Now` par click karein.
       - App MySQL me query karke batayega:
         - Kitne naye records hain jo insert honge.
         - Kitne purane records hain jo duplicate hone ki wajah se skip honge.
       - Aap skipped duplicate records ko CSV me download bhi kar sakte hain!

    6. **Step 5: Upload:**
       - `Confirm & Upload to MySQL` dabayein. Real-time progress bar ke sath data insert ho jayega.
    """)
