# Laporan Akhir: Pub-Sub Log Aggregator Terdistribusi

**Nama:** Nabil Ahmed Savero

**NIM:** 11221041

**Mata Kuliah:** Sistem Terdistribusi

**link video youtube:** https://youtu.be/42GRHAMRUIs?si=V3CFJfyNPBsfcGqn

---

## 1. Ringkasan Sistem dan Arsitektur

Sistem ini adalah **Pub-Sub Log Aggregator Terdistribusi** yang dirancang untuk menangani pengumpulan *event log* dari berbagai sumber secara *asynchronous*. Sistem dibangun menggunakan pendekatan *microservices* yang diorkestrasi dengan **Docker Compose**, menjamin isolasi lingkungan dan kemudahan *deployment*.

Secara arsitektur, sistem terdiri dari tiga layanan utama:
1.  **Publisher (Service):** Bertindak sebagai produsen data yang mensimulasikan pengiriman *event* dengan potensi duplikasi jaringan.
2.  **Aggregator (Service):** Berperan sebagai *Consumer* dan API Gateway. Komponen ini bertanggung jawab menerima pesan, memvalidasi skema, dan melakukan deduplikasi sebelum menyimpannya.
3.  **Storage (Database):** Layanan persistensi data (PostgreSQL/SQLite) yang berjalan di kontainer terpisah dengan volume terpasang (*named volume*) untuk menjamin durabilitas data.

Komunikasi antar layanan dilakukan melalui jaringan internal Docker (*internal bridge network*), sehingga komponen kritikal seperti database tidak terekspos ke jaringan publik, meningkatkan keamanan sistem sesuai prinsip *least privilege*.

---

## 2. Keputusan Desain

Sesuai ketentuan tugas, berikut adalah keputusan desain teknis yang diambil:

### A. Idempotency & Deduplication
Untuk menangani karakteristik jaringan *at-least-once delivery*, sistem menerapkan pola **Idempotent Consumer**.
* **Strategi:** Deduplikasi berbasis penyimpanan persisten (*Persistent Dedup Store*).
* **Implementasi:** Setiap pesan wajib memiliki `event_id` (UUIDv4). Deduplikasi tidak dilakukan di memori aplikasi (yang hilang saat *restart*), melainkan ditegakkan di level database. Jika `Aggregator` menerima pesan dengan ID yang sudah ada di DB, pesan tersebut akan ditolak atau diabaikan secara aman, memastikan *state* sistem tidak berubah.

### B. Dedup Store
Dipilih **Database Relasional (SQL)** dibandingkan *in-memory store* (seperti Redis) untuk deduplikasi utama.
* **Alasan:** Durabilitas. Jika container *crash* dan *restart*, data deduplikasi di RAM akan hilang, menyebabkan potensi pemrosesan ulang pesan lama. Dengan SQL + Docker Volume, riwayat ID tetap ada (*crash tolerance*).

### C. Transaksi & Kontrol Konkurensi
* **Isolation Level:** Menggunakan level **READ COMMITTED** (default pada banyak SQL DB).
* **Mekanisme:** Menggunakan *Database Constraints* (`UNIQUE INDEX` pada kolom `topic` + `event_id`) sebagai mekanisme *locking* implisit.
* **Alasan:** Level *Serializable* terlalu berat untuk performa tinggi. Dengan *Unique Constraint*, basis data secara atomik menjamin hanya satu transaksi penulisan yang sukses untuk ID yang sama, efektif mencegah *Race Condition* tanpa perlu *locking* manual yang kompleks di kode aplikasi.

### D. Ordering (Pengurutan)
Menggunakan strategi **Logical Ordering** berbasis *Client-Side Timestamp*.
* **Alasan:** Dalam sistem terdistribusi, *clock skew* antar server tidak terhindarkan. Waktu kedatangan di server (*arrival time*) tidak mencerminkan waktu kejadian sebenarnya. Timestamp dari *Publisher* lebih bernilai semantik bisnis (*causal ordering*), meskipun memiliki risiko jika jam klien tidak sinkron.

### E. Retry Mechanism
Sisi *Publisher* menerapkan logika **Retry dengan Exponential Backoff**. Jika request HTTP ke Aggregator gagal (misal 500 atau timeout), klien akan menunggu (misal: 1s, 2s, 4s) sebelum mengirim ulang. Ini menangani kegagalan jaringan sementara (*transient failures*).

---

## 3. Analisis Performa dan Metrik

Berdasarkan pengujian beban dan integrasi (*Integration Tests*) yang dilakukan menggunakan skrip uji otomatis (`pytest`) dan simulasi beban:

### Hasil Uji Konkurensi (Race Condition)
Dilakukan pengujian menggunakan 5 *concurrent workers* (threads) yang mengirimkan `event_id` yang sama persis secara bersamaan ke endpoint `/publish`.
* **Ekspektasi:** Hanya 1 data tersimpan, 4 lainnya ditolak/diabaikan.
* **Hasil:** Sistem berhasil menangani konflik. Basis data melempar *Integrity Error* pada 4 request duplikat, yang ditangkap oleh aplikasi sehingga tetap merespons status sukses/ignoring (idempotent). Tidak ada data ganda di tabel.

### Metrik Sampel (Dari Endpoint `/stats`)
Pada skenario pengujian fungsionalitas inti:
* **Total Received:** 92 events.
* **Unique Processed:** 87 events.
* **Duplicate Dropped:** 5 events.
* **Duplicate Rate:** ~5.4%.
* **Integritas:** 100% (87 + 5 = 92). Tidak ada data yang hilang (*lost update*) ataupun data ganda yang lolos (*phantom read*).

---

## 4. Keterkaitan dengan Teori (Bab 1–13)

### T1 (Bab 1): Karakteristik Sistem Terdistribusi
Coulouris et al. (2012) mendefinisikan sistem terdistribusi sebagai sistem di mana komponen perangkat keras/lunak berada di komputer yang terhubung jaringan dan berkomunikasi lewat pesan. Tiga karakteristik utamanya adalah: **Konkurensi** (komponen bekerja paralel), **Tidak ada jam global**, dan **Kegagalan independen**.
Dalam desain Pub-Sub Aggregator ini, karakteristik tersebut sangat terlihat. *Publisher* dan *Aggregator* berjalan sebagai proses konkuren dalam kontainer berbeda. Ketiadaan jam global diatasi dengan tidak bergantung pada waktu server untuk urutan kejadian log, melainkan *timestamp* payload. Kegagalan independen terlihat ketika *Publisher* tetap hidup meski *Aggregator* mati sementara. *Trade-off* utamanya adalah kompleksitas: kita mendapatkan skalabilitas dan *decoupling*, namun kehilangan kesederhanaan *debugging* dan konsistensi instan yang dimiliki sistem monolitik tersentralisasi.

### T2 (Bab 2): Arsitektur Publish-Subscribe vs Client-Server
Arsitektur Client-Server tradisional bersifat *synchronous* dan *tightly coupled* secara waktu; klien harus menunggu server merespons. Menurut Van Steen dan Tanenbaum (2017), arsitektur Pub-Sub dipilih untuk kasus ini karena menawarkan **Referential Decoupling** (Publisher tidak perlu tahu siapa/di mana Consumer) dan **Temporal Decoupling** (Pihak yang berkomunikasi tidak perlu aktif bersamaan).
Alasan teknis pemilihan ini untuk *Log Aggregator* adalah penanganan *burst traffic*. Jika menggunakan Client-Server (REST biasa tanpa queue/buffer), lonjakan trafik log dapat membebani server hingga *timeout*. Dengan pola Pub-Sub (meski disimulasikan via HTTP async di tugas ini), Publisher dapat "menembak" data secepat mungkin (*fire-and-forget* logic), meningkatkan *throughput* sistem secara keseluruhan dibanding model *blocking* request-response.

### T3 (Bab 3): At-least-once Delivery & Idempotent Consumer
Dalam komunikasi jaringan yang tidak dapat diandalkan (*unreliable network*), mencapai semantik *Exactly-Once* di lapisan transport adalah mustahil (dikenal sebagai *Two Generals Problem*). Protokol TCP menjamin paket sampai, tapi tidak menjamin aplikasi berhasil memprosesnya sebelum koneksi putus (Coulouris et al., 2012).
Oleh karena itu, sistem ini mengadopsi pendekatan pragmatis: Jaringan menjamin **At-least-once delivery** (pesan pasti sampai minimal sekali, mungkin lebih). Konsekuensinya adalah duplikasi pesan. Untuk "memperbaiki" ini di level aplikasi, kita wajib menggunakan **Idempotent Consumer**. Sesuai definisi Bab 3, idempotensi menjamin bahwa $f(f(x)) = f(x)$. Dalam rancangan saya, fungsi `process_event(id)` akan menghasilkan *state* database yang sama (hanya satu baris log tersimpan) tidak peduli berapa kali fungsi itu dipanggil dengan ID yang sama.

### T4 (Bab 4): Penamaan (Naming) & Deduplikasi
Sistem terdistribusi memerlukan skema penamaan untuk mengidentifikasi entitas (sumber daya). Proyek ini menggunakan skema **Flat Naming** berupa UUID (Universally Unique Identifier) versi 4. Menurut Van Steen dan Tanenbaum (2017), *flat name* adalah pengenal berupa bit acak yang tidak memuat informasi lokasi, namun sangat efisien untuk perbandingan identitas mesin.
Pilihan ini krusial untuk deduplikasi. Jika kita menggunakan *Structured Naming* atau *Sequence Number* dari satu server pusat, server tersebut akan menjadi *Single Point of Failure* dan *bottleneck*. Dengan UUID, setiap Publisher dapat men-generate nama unik secara independen (*collision-resistant*). Deduplikasi menjadi operasi sederhana: "Apakah nama (UUID) ini sudah ada di daftar?". Tanpa skema penamaan yang unik secara global ini, deduplikasi terdistribusi yang kuat sulit dicapai.

### T5 (Bab 5): Ordering & Logical Clocks
Tantangan utama di Bab 5 adalah ketiadaan referensi waktu absolut. *Physical Clock* antar kontainer Docker bisa saja mengalami *drift*. Menggunakan waktu kedatangan (*Arrival Time*) di Aggregator untuk pengurutan log berisiko merusak kausalitas jika terjadi *network delay* (pesan kejadian A dikirim duluan tapi sampai belakangan dibanding kejadian B).
Solusi praktis rancangan ini adalah menggunakan *timestamp* dari sisi Publisher sebagai bentuk sederhana dari **Logical Ordering** berbasis waktu fisik klien. Walaupun tidak seakurat *Lamport Clock* atau *Vector Clock* untuk menangkap hubungan *happened-before* yang kompleks, pendekatan ini cukup untuk *Log Aggregator*. Batasannya adalah kita mempercayai jam klien; jika jam Publisher *reset* ke tahun 1970, log akan terurut salah. Namun dampaknya hanya pada tampilan urutan, tidak merusak integritas data penyimpanan.

### T6 (Bab 6): Toleransi Kegagalan (Failure Modes)
Sistem ini dirancang menghadapi **Omission Failures** (paket hilang) dan **Crash Failures** (proses mati). Van Steen dan Tanenbaum (2017) menjelaskan konsep *masking failures*.
1.  **Retry:** Publisher melakukan *retry* untuk menutupi *omission failure* jaringan.
2.  **Durable Storage:** Aggregator menggunakan Docker Volume untuk memitigasi *crash failure*. Tanpa volume, jika kontainer Aggregator/DB *crash* dan di-*restart* oleh Docker, memori RAM akan bersih (*amnesia*). Ini berbahaya karena sistem akan lupa ID mana yang sudah diproses (*dedup store* kosong), melanggar integritas saat *recovery*. Dengan *bind mounts/volumes*, state deduplikasi tersimpan di disk host, memungkinkan *graceful recovery*.

### T7 (Bab 7): Konsistensi & Replikasi
Sistem *single-node database* dalam tugas ini menyederhanakan masalah replikasi, namun fokus utama adalah **Data-Centric Consistency**. Karena adanya mekanisme deduplikasi dan *retry*, sistem menjamin properti konsistensi data yang kuat di level penyimpanan.
Meskipun Publisher mengirim data berkali-kali (berpotensi inkonsisten sementara di jaringan), Aggregator bertindak sebagai penjaga gerbang (*serialization point*) yang memaksa konsistensi. Konsep ini berkaitan dengan model konsistensi di mana operasi penulisan yang sukses ke penyimpanan deduplikasi menjadi penanda final (*commit point*). Idempotensi adalah kunci di sini: ia mengubah input yang tidak deterministik (bisa 1 atau 100 pesan sama) menjadi output yang deterministik (1 record DB), menjaga konsistensi data agregat.

### T8 (Bab 8): Desain Transaksi (ACID)
Coulouris et al. (2012) menekankan pentingnya ACID (*Atomicity, Consistency, Isolation, Durability*) dalam transaksi terdistribusi. Dalam rancangan saya, fokus utama adalah:
* **Atomicity:** Operasi penyimpanan data log dan penandaan "ID telah diproses" dilakukan dalam satu transaksi database. Prinsip "All or Nothing" diterapkan; sistem tidak boleh menyimpan payload log tapi gagal mencatat ID-nya (karena akan menyebabkan duplikasi masa depan).
* **Isolation:** Mencegah interferensi antar transaksi yang berjalan bersamaan. Strategi yang dipilih adalah **Read Committed** dengan bantuan *Constraint Database*. Ini menghindari fenomena *Dirty Reads*.
* **Lost Update Avoidance:** Strategi utamanya adalah *pessimistic enforcement* melalui skema database. Jika kita membaca dulu baru menulis (`SELECT` lalu `INSERT`) tanpa transaksi, *Lost Update* pasti terjadi. Dengan melakukan `INSERT` yang memiliki constraint unik, DB engine menjamin atomisitas tersebut.

### T9 (Bab 9): Kontrol Konkurensi
Bab ini membahas bagaimana menangani akses simultan ke sumber daya. Dalam skenario *multi-worker* Aggregator, *race condition* adalah ancaman nyata. Tanpa kontrol, dua worker bisa meloloskan ID yang sama.
Rancangan ini menggunakan pendekatan **Optimistic Concurrency Control** (OCC) yang didelegasikan ke Database Management System. Alih-alih menggunakan *Locking* eksplisit di level aplikasi Python (seperti `mutex`) yang tidak bekerja di lingkungan multi-container/multi-process, saya memanfaatkan fitur **Unique Constraint** pada kolom `event_id`.
Pola **Idempotent Write Pattern** diterapkan: Lakukan `INSERT`. Jika sukses -> Commit. Jika gagal karena `IntegrityError` (konflik unik) -> Rollback dan anggap sukses (karena barang sudah ada). Ini jauh lebih efisien dan aman dari *deadlock* dibandingkan strategi *locking* manual pada tabel.

### T10 (Bab 10–13): Orkestrasi & Keamanan
Bab 12 membahas sistem berbasis web dan koordinasi. **Docker Compose** bertindak sebagai orkestrator lokal yang mendefinisikan topologi sistem.
* **Keamanan Jaringan (Bab 11):** Sesuai prinsip keamanan, isolasi jaringan diterapkan. Kontainer `storage` (Database) tidak memetakan port `5432` ke *host machine* (`ports: []`). Ia hanya bisa diakses oleh `aggregator` melalui jaringan internal Docker (`dns name: storage`). Ini mencegah serangan langsung ke database dari luar lingkungan Compose.
* **Observability (Bab 13):** Untuk memantau "kesehatan" sistem terdistribusi, endpoint `/stats` disediakan sebagai mekanisme *monitoring* sederhana. Ini menggantikan peran sistem monitoring kompleks (seperti Prometheus) untuk skala tugas ini, memberikan visibilitas terhadap laju pesan masuk dan efektivitas deduplikasi.

---

## Daftar Pustaka

Coulouris, G., Dollimore, J., Kindberg, T., & Blair, G. (2012). *Distributed Systems: Concepts and Design* (Ed. ke-5). Addison-Wesley.

Tanenbaum, A. S., & van Steen, M. (2017). *Distributed Systems: Principles and Paradigms* (Ed. ke-3). CreateSpace Independent Publishing Platform.