---
title: "Vintaj MY: arkib terbuka vintaj bertarikh statistik monetari dan kewangan Malaysia"
author: "Aiman Malib (Sasa Teguh, Perak, Malaysia) · ORCID 0009-0000-1719-9800"
date: "{{tarikh}} · Deskriptor data, versi {{versi_kertas}}"
---

## Abstrak

Statistik rasmi berubah selepas kali pertama diterbitkan, dan kajian ramalan serta dasar memerlukan data seperti yang diketahui
pada masa itu. Arkib data masa nyata sebegini wujud untuk Amerika Syarikat (ALFRED, set data masa nyata Fed Philadelphia), tetapi
kami tidak menemui satu pun untuk Malaysia. Vintaj MY mengarkib setiap versi setiap dataset di portal data terbuka Bank Negara
Malaysia (data.bnm.gov.my): {{dataset}} dataset tentang kadar faedah, kadar pertukaran, wang dan kredit, pembayaran, insurans dan
takaful, kewangan kerajaan dan sektor luar, dengan cerapan sejak {{obs_awal_tahun}}. Tangkapan bermula pada {{vintaj_pertama}}
dan berjalan setiap 3 jam dengan permintaan HTTP bersyarat. Setiap dataset disimpan sebagai sejarah peringkat baris: setiap baris
membawa masa ia mula dilihat dan masa ia digantikan atau dibuang, bersama jadual nilai yang disemak semula, indeks versi dan
definisi dataset ({{medan_jumlah}} medan berdokumen dan {{glosari_jumlah}} entri glosari). Sebelum keluaran, setiap versi yang
disimpan dibina semula dari sejarah dan dibanding baris demi baris dengan fail asal ({{disahkan}} tepat dalam keluaran ini). Data,
pengarkib (lesen MIT) dan pelayan Model Context Protocol baca sahaja untuk pembantu AI adalah terbuka.

## 1. Latar belakang

Statistik yang diterbitkan ialah kenyataan tentang masa lalu yang boleh berubah: angka bulanan disemak semula apabila penyata lewat
diterima, siri diasaskan semula, jadual disusun semula dan sesetengah dataset berhenti disediakan. Croushore dan Stark [1]
menunjukkan bahawa penilaian ramalan bergantung pada vintaj data yang dipakai, dan Orphanides [2] menunjukkan bahawa peraturan
dasar yang dianggar atas data yang telah disemak menggambarkan keputusan yang tidak mungkin dibuat dengan data yang ada pada masa
itu. Penyelidik di Amerika Syarikat boleh mengambil vintaj lepas dari ALFRED [3] dan set data masa nyata Federal Reserve Bank of
Philadelphia [4].

Bank Negara Malaysia menerbitkan {{dataset}} dataset di portal data terbuka baharu (data.bnm.gov.my) dengan fail Parquet dan CSV
statik serta API. Portal hanya menunjukkan versi semasa setiap dataset. Termanya menyatakan bahawa bank "does not provide a guarantee that
any data will be provided continuously" [5], dan dokumentasi API menyatakan bahawa jadual yang berhenti dikemas kini tidak lagi
disediakan dan laluan API lama akan ditutup [6]. Pada 28 November 2026 Internet Archive tidak menyimpan sebarang tangkapan portal
itu (pertanyaan CDX), dan carian di GitHub serta Hugging Face tidak menemui arkib fail-failnya. Vintaj yang tidak disimpan sesiapa
tidak boleh dipulihkan kemudian, jadi arkib ini bermula bersama portal itu sendiri.

## 2. Data sumber

Portal mengumpulkan dataset dalam {{n_seksyen}} seksyen. Seksyen terbesar disenaraikan di bawah; katalog penuh ada dalam keluaran
(`bnm/katalog.parquet`).

{{jadual_seksyen}}

{{jadual_kekerapan}}

Cerapan bermula pada {{obs_awal_tahun}}, dan {{dataset_sebelum_1990}} dataset bermula sebelum 1990. Jadual terbesar ialah
{{terbesar}}. Setiap halaman dataset menerbitkan definisi dengan nama, jenis dan huraian medan (termasuk unit), glosari, nota
metodologi, masa kemas kini terakhir dan cara memetik; definisi ini diarkib bersama data.

Data diterbitkan di bawah Terms of Use for BNM Datasets [5], yang membenarkan penyalinan, pengedaran semula, penggunaan komersial
dan penggabungan dengan data lain, dengan syarat sumber dinyatakan ("Source: Bank Negara Malaysia"), terma dipautkan, dan pengguna
tidak membayangkan sokongan atau menghasilkan semula nama atau lambang bank pada data. Vintaj MY mematuhi syarat ini; ia tidak
bergabung dengan, dan tidak disokong oleh, Bank Negara Malaysia.

## 3. Kaedah

**Tangkapan.** Setiap 3 jam pengarkib membaca katalog dan meminta setiap fail dataset dengan nilai `ETag` dan `Last-Modified`
jawapan sebelumnya. Fail yang tidak berubah dijawab HTTP 304 tanpa pemindahan data. Fail yang berubah disimpan sekali mengikut
cincangan SHA-256 dan ditambah ke indeks (`catatan/fail.jsonl`) bersama masa tangkapan, cincangan versi sebelumnya, saiz dan
pengepala pelayan. Permintaan dijarakkan satu saat. Ralat sementara (HTTP 403, 429, 5xx dan ralat rangkaian) dicuba semula dan
tidak pernah direkod sebagai versi; selepas enam ralat sementara berturut-turut larian berehat sekali, kemudian berhenti awal, dan
larian seterusnya menyambung. HTTP 404 dan 410 direkod sebagai dataset dibuang. Definisi dataset ditangkap sehari sekali; objek
definisi baharu disimpan hanya apabila kandungannya berubah, manakala cap kemas kini direkod dalam log.

**Sejarah.** Bagi setiap dataset, setiap versi baharu dibanding dengan baris terbuka dalam sejarahnya menggunakan beza multiset
atas baris penuh. Baris yang hilang diberi `vintaj_hingga`; baris yang muncul dimasukkan dengan `vintaj_dari`. Hasilnya ialah
dimensi berubah perlahan jenis 2 [7]: dataset seperti pada masa t ialah set baris dengan `vintaj_dari <= t` dan sama ada tiada
`vintaj_hingga` atau `vintaj_hingga > t`. Revisi direkod apabila baris yang hilang dan baris yang muncul berkongsi kunci yang sama
tetapi berbeza pada lajur nilai; kunci ialah set terkecil lajur bukan nombor yang unik dalam versi itu. Apabila lajur dataset
berubah, sejarahnya ditutup dan diteruskan dalam segmen baharu. Masa ialah masa tangkapan dalam UTC.

**Keluaran.** Keluaran menyalin jadual sejarah, revisi dan versi, katalog dan definisi terkini, serta log tangkapan. Semua angka
dalam kad set data dan deskriptor ini dijana dari fail keluaran itu.

## 4. Rekod data

| Laluan | Kandungan |
|---|---|
| `bnm/sejarah/<dataset>.parquet` | lajur dataset + `vintaj_dari` dan `vintaj_hingga` (UTC) |
| `bnm/revisi/<dataset>.parquet` | `vintaj`, `kunci` (JSON), `lajur`, `lama`, `baru` |
| `bnm/versi.parquet` | satu baris setiap versi: SHA-256, masa tangkapan, `Last-Modified` pelayan, baris, baris ditambah, dibuang dan disemak |
| `bnm/katalog.parquet` | katalog pada tangkapan terkini |
| `bnm/meta/<dataset>.json` | definisi pada tangkapan terkini |
| `bnm/catatan/*.jsonl` | log versi, perubahan katalog, perubahan definisi dan larian tangkapan |

Keluaran ini mengandungi {{versi}} versi bagi {{dataset}} dataset, {{baris_semasa}} baris dalam vintaj terkini dan
{{baris_sejarah}} baris dalam jadual sejarah ({{saiz_mb}} MB). Data seperti yang diterbitkan pada sesuatu masa boleh dibaca dengan
satu pertanyaan:

```sql
SELECT * EXCLUDE (vintaj_dari, vintaj_hingga)
FROM 'bnm/sejarah/opr_decisions.parquet'
WHERE vintaj_dari <= TIMESTAMP '2026-12-01 00:00:00'
  AND (vintaj_hingga IS NULL OR vintaj_hingga > TIMESTAMP '2026-12-01 00:00:00');
```

## 5. Pengesahan teknikal

**Bina semula tepat.** Bagi setiap versi yang fail asalnya masih disimpan, pengarkib membina semula dataset seperti pada masa
tangkapan dari sejarah dan membandingkannya dengan fail asal dalam kedua-dua arah (beza multiset). Dalam keluaran ini {{disahkan}}
versi sepadan tepat. Suite ujian (21 ujian) meliputi versi baharu, nilai disemak semula, baris dibuang dan berganda, perubahan
skema, objek hilang, jawapan HTTP 304, 403, 404 dan 410, pengawal ruang cakera dan pelayan pertanyaan, dan dijalankan pada setiap
komit.

**Cap masa pelayan tidak mentarikhkan keluaran.** Pada tangkapan pertama, kesemua {{umur_90h}} daripada {{umur_n}} fail membawa
masa `Last-Modified` dalam tempoh 90 hari sebelum tangkapan (umur median {{umur_median_h}} hari; {{umur_7h}} dalam 7 hari,
{{umur_30h}} dalam 30 hari). Dataset yang bermula seawal {{obs_awal_tahun}} itu menunjukkan masa portal menjana fail, bukan masa
angka mula diterbitkan. Atas sebab ini arkib memakai masa tangkapannya sendiri dan menyimpan nilai pelayan secara berasingan.

**Sekatan.** Portal berada di belakang rangkaian penghantaran kandungan yang kadang-kadang menolak permintaan dari alamat pusat
data. Paling banyak {{larian_ralat_maks}} daripada {{larian_diperiksa_maks}} permintaan dalam satu larian ditolak dengan HTTP 403
dalam larian keluaran ini; permintaan itu dicuba semula dan bukan sebahagian daripada indeks versi.

## 6. Nota penggunaan dan had

- Tiada vintaj sebelum {{vintaj_pertama}}. Masa tangkapan dibatasi jadual 3 jam dan gangguan pengarkib; `catatan/larian.jsonl`
  menyenaraikan setiap larian.
- Revisi dikesan dari data, bukan dari nota keluaran. Angka rasmi ialah angka di portal.
- Keluaran diberi versi di Zenodo; salinan Hugging Face dikemas kini lebih kerap. Pakej `vintaj` menjawab pertanyaan "seperti pada
  masa t" secara terus dan menyediakan pelayan Model Context Protocol [8] dengan carian dataset dalam bahasa Inggeris dan Melayu.

## 7. Ketersediaan

- Data: https://huggingface.co/datasets/sasateguh/vintaj-my dan rekod Zenodo keluaran ini. Nilai dataset: Terms of Use for BNM
  Datasets; jadual dan log yang dicipta projek: CC BY 4.0.
- Kod: https://github.com/sasateguh/vintaj (MIT).

## 8. Penggunaan AI

Pengarkib, ujian dan draf pertama deskriptor ini ditulis dengan bantuan Claude (Anthropic). Penulis menyemak kod dan teks,
menjalankan ujian, dan membandingkan setiap versi yang disimpan dengan fail asal. Semua angka dalam deskriptor ini dijana oleh
skrip dari fail keluaran.

## Rujukan

1. Croushore, D. dan Stark, T. (2001). A real-time data set for macroeconomists. *Journal of Econometrics*, 105(1), 111–130.
2. Orphanides, A. (2001). Monetary policy rules based on real-time data. *American Economic Review*, 91(4), 964–985.
3. Federal Reserve Bank of St. Louis. ALFRED: Archival Federal Reserve Economic Data. https://alfred.stlouisfed.org
4. Federal Reserve Bank of Philadelphia. Real-Time Data Set for Macroeconomists. https://www.philadelphiafed.org/surveys-and-data/real-time-data-research
5. Bank Negara Malaysia. Terms of Use for BNM Datasets. https://data.bnm.gov.my/terms-of-use
6. Bank Negara Malaysia. Open API: Versioning. https://data.bnm.gov.my/openapi/versioning
7. Kimball, R. dan Ross, M. (2013). *The Data Warehouse Toolkit*, edisi ke-3. Wiley.
8. Model Context Protocol. Specification. https://modelcontextprotocol.io
