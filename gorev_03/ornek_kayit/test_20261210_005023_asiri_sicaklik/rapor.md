# Jet Motoru Test Raporu

| Bilgi | Değer |
|---|---|
| Test klasörü | `test_20261210_005023_asiri_sicaklik` |
| Başlangıç | 2026-12-10 00:50:23.749 |
| Senaryo | `asiri_sicaklik` |
| Kayıt süresi | 40,8 s |
| Örnek sayısı | 816 (geçersiz değer içeren: 0) |
| Örnekleme hızı | 20,0 Hz (ayar: 20 Hz, medyan örnek aralığından) |
| En uzun örnek aralığı | 0,08 s (t = 37,33 s) |
| Son durum | **ACIL_DURDURMA** (t = 32,78 s) — Egzoz sıcaklığı 2,0 s boyunca sınır üstünde kaldı |
| Bitiş sebebi | ACIL_DURDURMA sonrası 8 s kayıt tamamlandı |

## Kanal özetleri (tüm test)

Yalnızca geçerli örnekler kullanılır. Standart sapma örneklem standart sapmasıdır (n − 1). Aşım sayısı, değerin bir sınırı geçip histerezis payıyla geri dönmesine kadar süren her aşımı bir kez sayar; aşım süresi bu aşımların toplamıdır.

| Kanal | Birim | En yüksek | Ortalama | Std. sapma | Sınırlar | Aşım sayısı | Aşım süresi (s) |
|---|---|---:|---:|---:|---|---:|---:|
| Devir | rpm | 151 091 | 83 914 | 57 797 | alt 30 000 · üst 155 000 (0,5 s) · kritik 165 000 | 0 | 0,00 |
| Egzoz sıcaklığı | °C | 776,4 | 535,5 | 158,0 | üst 750 (2,0 s) · kritik 850 | 1 | 2,30 |
| İtki | N | 102,3 | 46,1 | 43,3 | üst 110 (1,0 s) · kritik 125 | 0 | 0,00 |
| Yakıt akışı | ml/dk | 392,4 | 196,0 | 150,5 | üst 420 (1,0 s) · kritik 480 | 0 | 0,00 |

## Kararlı çalışma istatistikleri

Tüm testin ortalaması rölanti, ivmelenme ve duruşu karıştırır. Bu tablo yalnızca motorun oturduğu örnekleri kullanır: gaz komutu rölantide ya da tam gazda en az 5,0 s sabit ve devir, bölümün ilk 1 s'lik ortalamasının ±%2 (en az 5σ) bandında. Değerler ortalama ± standart sapmadır.

| Bölge | Süre (s) | Devir (rpm) | Egzoz sıcaklığı (°C) | İtki (N) | Yakıt akışı (ml/dk) |
|---|---:|---:|---:|---:|---:|
| Rölanti | 3,0 | 34 775 ± 381 | 442,9 ± 5,1 | 5,3 ± 0,8 | 90,3 ± 3,7 |
| Tam gaz | 9,8 | 149 973 ± 384 | 712,2 ± 31,9 | 99,9 ± 0,8 | 380,1 ± 4,2 |

## Olaylar

| t (s) | Olay | Kanal | Değer | Durum | Açıklama |
|---:|---|---|---:|---|---|
| 0,00 | TEST_BASLADI |  |  | NORMAL | senaryo asiri_sicaklik, 20 Hz, süre 60 s |
| 30,78 | SINIR_ASIMI | Egzoz sıcaklığı | 756,2 °C | UYARI | üst sınır |
| 32,78 | ACIL_DURDURMA | Egzoz sıcaklığı | 774,0 °C | ACIL_DURDURMA | Egzoz sıcaklığı 2,0 s boyunca sınır üstünde kaldı |
| 32,78 | YAKIT_KESILDI |  |  | ACIL_DURDURMA | motora yakıt kesme komutu gönderildi |
| 33,08 | SINIR_NORMALE_DONDU | Egzoz sıcaklığı | 735,6 °C | ACIL_DURDURMA | aşım 2,30 s sürdü |
| 40,83 | TEST_BITTI |  |  | ACIL_DURDURMA | ACIL_DURDURMA sonrası 8 s kayıt tamamlandı |

## Grafikler

Kırmızı kesikli çizgi uyarı sınırı, koyu düz çizgi kritik sınır, turuncu kesikli çizgi alt sınırdır. Turuncu bant UYARI, kırmızı / mor bant ACIL_DURDURMA / GUVENLI_DURUM, taralı alan veri gelmeyen süre, kırmızı × geçersiz değerdir. Alttaki panelde gaz komutu ve kararlı bölgeler görünür.

![Ölçümler](grafik.png)
