# Pub-Sub Log Aggregator (UAS Sistem Terdistribusi)

**Nama:** [Nama Lengkap Kamu]
**NIM:** [NIM Kamu]

Repositori ini berisi implementasi sistem **Distributed Log Aggregator** dengan pola Publish-Subscribe. Sistem dirancang untuk menangani konkurensi tinggi, menjamin *idempotency* (bebas duplikasi), dan memastikan integritas data menggunakan transaksi basis data (ACID).

---

## 📺 Video Demo
**https://youtu.be/42GRHAMRUIs?si=V3CFJfyNPBsfcGqn**

*(Video mencakup: Demo Arsitektur, Build Docker, Test Idempotency, Uji Race Condition, dan Persistensi Data)*

---

## 🏗️ Arsitektur Sistem

Sistem diorkestrasi menggunakan **Docker Compose** dengan layanan berikut:

1.  **Aggregator (Service):**
    * Bertindak sebagai Consumer dan API Gateway.
    * Menerima event JSON, memvalidasi skema, dan melakukan deduplikasi.
    * Menyimpan data valid ke database.
2.  **Publisher (Service):**
    * Mensimulasikan pengiriman event log ke Aggregator.
    * Memiliki logika *retry* untuk menangani kegagalan jaringan sementara.
3.  **Storage (Database):**
    * Basis data relasional (PostgreSQL/SQLite) untuk persistensi data.
    * Menggunakan **Docker Volume** agar data aman meskipun container di-restart.
    * Terisolasi dalam jaringan internal (tidak terekspos ke host machine).

---

## 🚀 Cara Menjalankan (Build & Run)

Pastikan **Docker** dan **Docker Compose** sudah terinstal.

1.  **Clone / Buka folder proyek:**
    ```bash
    cd uas-sistem-terdistribusi
    ```

2.  **Jalankan Sistem:**
    Perintah ini akan mem-build image dan menjalankan container dalam mode detached.
    ```bash
    docker compose up --build
    ```

3.  **Akses Aplikasi:**
    Setelah log menunjukkan server *ready*, akses endpoint berikut:
    * **Base URL:** `http://localhost:8080`

---

## 🧪 Cara Menjalankan Testing

Proyek ini dilengkapi dengan **13 Integration Tests** menggunakan `pytest` untuk menguji validasi API, Idempotency, dan Race Condition.

1.  Pastikan sistem sedang berjalan (`docker compose up`).
2.  Buka terminal baru, masuk ke folder `tests`:
    ```bash
    cd tests
    ```
3.  Instal dependensi test (jika belum):
    ```bash
    pip install pytest pytest-asyncio httpx
    ```
4.  Jalankan test suite:
    ```bash
    pytest -v
    ```

---

## 📡 Dokumentasi API Endpoints

### 1. Publish Event
Mengirim event baru ke sistem.
* **URL:** `POST /publish`
* **Body (JSON):**
    ```json
    {
      "topic": "user-login",
      "event_id": "uuid-v4-unik",
      "timestamp": "2025-01-01T10:00:00Z",
      "payload": { "username": "admin" }
    }
    ```

### 2. Get Events
Melihat daftar event yang berhasil diproses (ter-deduplikasi).
* **URL:** `GET /events`
* **Query Param:** `?topic=nama_topik` (Opsional)

### 3. System Stats
Melihat metrik performa dan efektivitas deduplikasi.
* **URL:** `GET /stats`
* **Response:**
    ```json
    {
      "received": 100,
      "unique_processed": 95,
      "duplicate_dropped": 5
    }
    ```

---

## 🛡️ Keputusan Desain & Fitur Utama

1.  **Idempotent Consumer:**
    Menggunakan `event_id` (UUIDv4) untuk mendeteksi duplikasi. Request yang dikirim berulang kali (karena *network retry*) dijamin hanya diproses satu kali.

2.  **Concurrency Control (ACID):**
    Menggunakan **Database Transaction** dengan level isolasi *Read Committed* dan *Unique Constraints*. Ini mencegah *Race Condition* saat banyak worker mengirim data yang sama secara bersamaan.

3.  **Persistence:**
    Data disimpan menggunakan **Named Volumes**, sehingga data log dan statistik tidak hilang saat container dihapus/dibuat ulang (*Crash Tolerance*).

4.  **Internal Network Security:**
    Database tidak membuka port ke publik, hanya bisa diakses oleh Aggregator melalui jaringan internal Docker.