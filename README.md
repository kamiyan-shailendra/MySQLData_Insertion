# 🚀 MySQL Data Uploader & Deduplicator Web Application

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://share.streamlit.io)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)

An enterprise-grade, high-performance web application designed to upload and append massive CSV and Excel datasets (`.xlsx`, `.xls` up to 100MB+ / 500k+ rows) into MySQL databases with **automatic smart duplicate checking and skipping**.

---

## 🌟 Key Features

1. **⚡ Blazing Fast Excel Processing (Calamine Engine):**
   - Uses Rust-powered `python-calamine` to parse 30MB+ / 400,000+ row Excel files in **~11 seconds** (10x faster than openpyxl).
   - In-memory session caching prevents repeated parsing delays.

2. **🛡️ 100% Automated Duplicate Detection & Prevention:**
   - **Smart Composite Key (CONCAT):** Automatically detects transaction natural keys (e.g. `Document Num + Part Num + Consignee + Day + Month Year`).
   - **Vectorized C-Speed Lookup:** Uses Pandas `.isin()` hashing to match 400k records in **under 1.5 seconds**.
   - **Partition-Aware Database Filtering:** When checking against multi-million row tables (5.5M+ rows), queries are scoped by target month/year partitions, preventing full-table scan lags.

3. **📊 Interactive Pre-Upload Inspection (Dry Run):**
   - Shows detailed metric cards: Total Rows, Ready to Insert (New), Existing DB Duplicates (Skipped), and Internal Duplicates.
   - **Audit Export:** 1-Click download of skipped duplicate rows as CSV.

4. **🚀 High-Throughput Batch Insert:**
   - Multi-row chunked inserting (2,500 - 5,000 rows/batch) inside transactions.
   - Real-time progress bar with percentage and row counter.

5. **☁️ Multi-Cloud Deployment Ready:**
   - Pre-configured for **Streamlit Community Cloud**, **Docker**, **Render**, **Railway**, and **AWS/GCP/Azure**.

---

## ☁️ Cloud Deployment Guide (क्लाउड पर डिप्लॉय करने के तरीके)

### Method 1: Streamlit Community Cloud (Recommended - Free & 1-Click)
1. Go to [share.streamlit.io](https://share.streamlit.io) and log in with GitHub.
2. Click **"New app"**.
3. Select this repository: `kamiyan-shailendra/MySQLData_Insertion`.
4. Set **Main file path**: `app.py`.
5. *(Optional for Cloud DB)*: Under **Advanced Settings** -> **Secrets**, paste your cloud database credentials:
   ```toml
   [mysql]
   host = "your-cloud-database-host.com"
   port = 3306
   user = "db_user"
   password = "db_password"
   database = "incentive_portal"
   ```
6. Click **Deploy!** Your app will be live with a public HTTPS URL.

> [!NOTE]
> When deployed to the cloud, ensure your MySQL database is accessible over the internet (e.g., AWS RDS, Aiven, PlanetScale, DigitalOcean, or a VPS with open MySQL port). A cloud app cannot directly connect to a local `localhost` database unless using an ngrok / SSH tunnel.

---

### Method 2: Docker / Cloud Run / AWS ECS
Build and run the containerized application with one command:

```bash
# Build the Docker image
docker build -t mysql-data-uploader .

# Run the container
docker run -p 8501:8501 \
  -e MYSQL_HOST=your-db-host \
  -e MYSQL_USER=root \
  -e MYSQL_PASSWORD=secret \
  -e MYSQL_DATABASE=incentive_portal \
  mysql-data-uploader
```

Access the app at `http://localhost:8501`.

---

### Method 3: Render or Railway (PaaS)
1. Link your GitHub repository `kamiyan-shailendra/MySQLData_Insertion`.
2. The platform will automatically detect `requirements.txt` and `Procfile`.
3. Add Environment Variables in the service settings (`MYSQL_HOST`, `MYSQL_USER`, `MYSQL_PASSWORD`, etc.).
4. The service will build and deploy automatically.

---

## 💻 Local Quickstart (Windows)

### Option 1 (1-Click Batch File):
Double-click **`run_app.bat`** in the project folder. The app will launch in your default browser at `http://localhost:8502`.

### Option 2 (Command Line):
```powershell
# Clone the repository
git clone https://github.com/kamiyan-shailendra/MySQLData_Insertion.git
cd MySQLData_Insertion

# Install dependencies
pip install -r requirements.txt

# Run the web app
streamlit run app.py --server.port 8502
```

---

## 📁 Repository Structure
```
MySQLData_Insertion/
├── .streamlit/
│   ├── config.toml           # Streamlit server config & 500MB upload limit
│   └── secrets.example.toml  # Cloud secrets template
├── sample_data/
│   ├── sample_employees.csv  # Test sample with intentional duplicates
│   └── sample_employees.xlsx
├── app.py                    # Main Streamlit Web Application
├── db_helper.py              # MySQL connection & high-speed batch insert
├── utils.py                  # Calamine parser, composite key builder & deduplicator
├── Dockerfile                # Production Docker container image
├── .dockerignore             # Docker build exclusions
├── Procfile                  # Render / Railway process file
├── runtime.txt               # Python runtime specification
├── requirements.txt          # Python dependencies
├── run_app.bat               # Windows 1-click desktop launcher
├── push_to_github.bat        # 1-click git push helper
└── README.md                 # Complete documentation
```

---

## 📄 License
This project is licensed under the MIT License.
