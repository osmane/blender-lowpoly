# Phase 9 — Gerçek Mesh Yüksek-Poligon Ölçekleme Handoff'u

**Hazırlanma tarihi:** 2026-08-22

**Durum:** Phase 9 tamamlandı — `SCALING_ACCEPTED_50K_BACKGROUND`; 50K
interaktif/UI kullanımı progress ve compute-içi cancellation fazı olmadan kabul
edilmedi

**Çalışma dalı:** `phase8-open-halfedge-collapse`

**Bağlayıcı taban:** `be8811a` (`docs: close Phase 8 acceptance`)

**Mevcut ürün sürümü:** VoluLithe `0.6.0`

**Belge kapsamı:** Phase 9 uygulama, kanıt ve sonraki güvenli yeniden başlama
noktası; benchmark runner değişiklikleri ürün motorunun sonucunu değiştirmez

> Ana karar: 50.000 üçgene dümdüz geçilmez. Aynı gerçek mesh ailesinin 10K ve
> 20K sürümleriyle doğruluk, süre ve bellek ölçeklemesi ölçülür. Yalnız yeşil
> kapı 50K FUSE koşusuna izin verir. 10K/20K Automatic/BOTH yalnız aynı ailenin
> FUSE kapısı yeşilse açılır; 50K BOTH ise 50K FUSE geçtikten sonra çalışır.

---

## 1. Belgenin yetkisi ve yeniden başlama noktası

Bu belge, Phase 8'den sonra gerçek yüksek-poligon mesh ölçeklemesini ele alan
tek yeniden başlama noktasıdır. Uygulamaya başlayan kişi önce şu sırayı izler:

1. `git status --short --branch` ile dal ve dirty sınırını doğrular;
2. bu belgeyi baştan sona okur;
3. `phase8-open-halfedge-collapse-handoff.md` içindeki final kabul kaydını ve
   `phase6-engine-performance-handoff.md` içindeki FUSE/BOTH ölçümlerini okur;
4. Bölüm 8'deki varlık ve ölçüm altyapısını tamamlamadan 10K/20K benchmark'ı
   başlatmaz;
5. Bölüm 10'daki devam/dur kapısını hesaplamadan 50K yüklemez veya çalıştırmaz.

Bu belge açıkça değiştirilmedikçe:

- 50K benchmark yalnız Blender `--background --factory-startup` sürecinde
  çalışır;
- tek bir Blender süreci birden fazla ağır yapılandırma taşımaz;
- timeout sonucu kısmi başarı sayılmaz;
- 50K foreground/UI denemesi yapılmaz;
- sonuç-koruma kapıları geçmeden performans optimizasyonu kabul edilmez;
- kullanıcıya ait `docs/images/` dosyaları resetlenmez, stash'lenmez, stage
  edilmez veya yeniden üretilmez.

---

## 2. Yeniden değerlendirilen güncel durum

### 2.1 Phase 8 tamamlanma durumu

Phase 8'de eksik geliştirme yoktur. Güncel dalın HEAD'i `be8811a`'dır ve Open
Mesh için gerçek `Fuse` ve `Automatic` motor yolları, PRESERVE/SIMPLIFY sınır
davranışı, Temporary Hole Fill, add-on aktarımı, paket ve foreground kabulü
tamamlanmıştır.

Phase 8'in son kayıtlı kabul kanıtı:

- Core: 137/137;
- Blender ana koşu: 16/16;
- Blender operator: 11/11;
- Blender geometry: 9/9;
- Blender simplify: 1/1;
- add-on grubu: 32/32;
- iki foreground süreç: 1500×900 ve 850×900;
- foreground üst çalışma boyutu: 324 üçgen;
- paket: `dist/volulithe-0.6.0.zip`, 60.752 bayt, 18 girdi;
- paket SHA-256:
  `271E9720D103CAEDAD9D31C073C5CC01CF20E3595EB8EA786680A5C583E16D85`.

Bu değerler Phase 8 kapanışında ölçülmüştür; bu dokümantasyon adımında bütün
suite yeniden çalıştırılmamıştır. Phase 9'un ilk uygulama commit'inden önce
Bölüm 9.1 preflight kapısı tekrar çalıştırılacaktır.

### 2.2 Canlı çalışma ağacı sınırı

Belge hazırlanırken:

```text
## phase8-open-halfedge-collapse
?? docs/images/
```

`docs/images/` önceden var olan kullanıcı verisidir ve kapsam dışıdır.
Tracked kaynaklarda staged veya unstaged değişiklik yoktur. `local-assets/`
`.gitignore` ile yok sayıldığı için bu belgenin ve gelecekteki kanıtların başka
checkout'a aktarılması kendiliğinden garanti edilmez; handoff dosyası açıkça
force-add edilmelidir.

### 2.3 Canlı makine profili

2026-08-22 canlı kontrolü:

| Alan | Değer |
|---|---|
| CPU | AMD Ryzen 5 8600G |
| Fiziksel / mantıksal çekirdek | 6 / 12 |
| Toplam RAM | 31,16 GiB |
| Kontrol anındaki boş fiziksel RAM | 17,92 GiB |
| Blender | 5.0.1 |
| Blender yolu | `C:\Program Files\Blender Foundation\Blender 5.0\blender.exe` |

Boş RAM değişken durumdur; her benchmark bankından hemen önce yeniden yazılır.
Başka uygulamaların yükü veya farklı güç/ısı profili altındaki ölçüm bağlayıcı
değildir.

### 2.4 Mevcut benchmark altyapısının sınırları

`metrics/run_volume_performance.py` şu yararlı temeli sağlar:

- Blender import, preflight, snapshot, setup, simplify, commit, operator ve
  toplam sürelerini ayrı kaydeder;
- 1 warm-up + N ölçülen tekrar yapabilir;
- input SHA-256, output fingerprint, tam report ve `SimplifyStats` sayaçlarını
  JSON/Markdown olarak yazar;
- tekrarlar arasında fingerprint/report/sayaç determinism'ini doğrular;
- `REMOVAL`, `FUSE`, `BOTH` seçebilir.

Fakat Phase 9 için olduğu haliyle yeterli değildir:

- yalnız Closed `VolumeState` ve `VOLUME_LIMIT` akışını kurar;
- Open Mesh, PRESERVE/SIMPLIFY ve Open displacement bütçelerini çalıştırmaz;
- ürün eşdeğeri Closed/Open `TARGET_RATIO` matrisini kurmaz;
- peak process working set/RSS ve pagefile baskısını ölçmez;
- süreç başına hard timeout veya atomik incomplete/complete artefact protokolü
  yoktur;
- core içindeki topology, candidate scan ve surface query sürelerini ayrı
  ölçmez; bu alanlar için sayaç vardır ama ayrı duvar-saati yoktur.

Bu yüzden mevcut runner'a gelişigüzel seçenek eklemek yerine Phase 9'a özel,
küçük fixture'larla test edilen bir runner/wrapper dilimi gerekir.

### 2.5 Cancellation gerçeği

Add-on'daki `cancel_requested` bugün yalnız transaction'ın:

1. compute başlamadan önce;
2. compute bitip commit başlamadan önce

kontrol edilir. `core.simplify()` iç döngüsünde kooperatif cancellation veya
progress callback yoktur. Dolayısıyla uzun compute sırasında kullanıcı
foreground Blender'ı güvenilir biçimde durduramaz.

Phase 9 benchmark güvenliği işletim sistemi süreç timeout'u ile sağlanır; bu,
ürün içi cancellation çözümü değildir. 50K sonuçları iyi olsa bile bu faz tek
başına “50K interaktif kullanıcı deneyimi hazır” iddiası üretemez.

---

## 3. Eldeki yüksek-poligon varlık envanteri

Varlıklar `local-assets/models/` altındadır ve Git tarafından yok sayılır.
Canlı dosya kimlikleri:

| Dosya | Üçgen | Bayt | SHA-256 | Durum |
|---|---:|---:|---|---|
| `animal_10044_triangles.obj` | 10.044 | 347.668 | `72E7F1430C1674E283987AE61B72B22DDC162CC9E36A8F217B16B7D64663F1AC` | Phase 6 yerel gerçek-model FUSE/BOTH çapası; kaynak/lisans manifesti eksik |
| `organic_creature_closed_50000_triangles.obj` | 50.000 | 1.995.294 | `940CC787BFE58C0131E8064D9B6704903EAE274D1908948E5F2D993A576CE5DB` | Closed sentetik/organik mühendislik canary'si; kaynak/generator/lisans eksik |
| `humanoid_closed_50000_triangles.obj` | 50.000 | 1.995.611 | `CA5EFE3BD477F38939CA14EF6D725D0CE8A4301BE6BB5FD9F7A39B798CF4FED9` | Closed sentetik/humanoid mühendislik canary'si; kaynak/generator/lisans eksik |
| `closed_cube_100000_triangles.obj` | 100.000 | 4.058.286 | `7BAAB6EF4F374E3CC22637BA3320EB92D728367476267256A55491690605F89E` | Sentetik watertight performans fixture'ı; gerçek-model kabulü değil |
| `sofa_obj.obj` | 50.180 | 7.324.598 | `EC8288C33672BF6468A1E305F75A28A8ACC44C62020AB648F55548C2046ACFD9` | Gerçek-model adayı; topology, component, triangulation ve lisans henüz bağlayıcı doğrulanmadı |

`Hi3D_Stylized Sporty Twin Tail Anime Girl ... .glb` ve
`14-rp_mei_posed_001_obj.zip` de yerel envanterdedir; büyük dosyalar bu belge
hazırlanırken import edilmemiştir. Kaynak/lisans ve topology preflight olmadan
bağlayıcı matrise alınamazlar.

Mevcut 50K Closed dosyaları yerel mühendislik smoke'u için kullanılabilir,
fakat kaynak/generator/lisans kaydı tamamlanmadan canonical, dağıtılabilir ürün
kabul varlığı sayılamaz. Phase 9 en az bir lisans/provenance kaydı açık gerçek
Closed model ve bir manifold-with-boundary Open model ister.

---

## 4. Tarihsel kanıtın doğru yorumu

### 4.1 Güncel yola en yakın 10K çapa

Phase 6'da `animal_10044_triangles.obj`, Blender 5.0.1, Closed
`VOLUME_LIMIT`, lokal %0,5, toplam %1 ve yüzey kapısı kapalı koşuldu:

| Yöntem | Süre | Final üçgen | Tekrar sözleşmesi |
|---|---:|---:|---|
| FUSE | 8,41 s | 1.032 | warm-up yok, tek ölçülen tekrar |
| BOTH | 29,74 s | 982 | warm-up yok, tek ölçülen tekrar |

Bu değerler planlama çapasıdır; Phase 9 regresyon eşiği değildir. Phase 9
ürün-eşdeğeri `TARGET_RATIO`, surface reference, üç tekrar ve aynı LOD ailesini
kullanacaktır.

### 4.2 Eski 50K ve 100K kanıtı

Eski `c3656fa...` dirty çalışma ağacı ve daha eski Removal/Volume Limit yolu:

| Varlık/profil | Üçgen | Core medyan/tek koşu | Yorum |
|---|---:|---:|---|
| Organic creature / Fast | 50.000 | 36,826 s | tek ölçüm; 14 üçgene kadar agresif Removal |
| Humanoid / Fast | 50.000 | 36,567 s | tek ölçüm; 12 üçgene kadar agresif Removal |
| Organic / Balanced | 50.000 | 94,494 s | tek ölçüm; surface gate açık |
| Humanoid / Balanced | 50.000 | 89,385 s | tek ölçüm; surface gate açık |
| Organic / Conservative | 50.000 | 214,211 s | tek ölçüm |
| Humanoid / Conservative | 50.000 | 139,571 s | tek ölçüm |
| Sentetik cube / Fast | 100.000 | 71,962 s medyan | üç tekrar; gerçek şekil karmaşıklığını temsil etmez |

Bu kanıt 50K/100K'nın makinede teknik olarak çalışabildiğini gösterir. Fakat
güncel `be8811a`, FUSE/BOTH, Open halfedge, aynı 10K→20K LOD ailesi veya ürün
eşdeğeri ayarları hakkında kabul kanıtı değildir. Eski süreler yeni sonuçların
yerine kopyalanmaz.

### 4.3 Yeniden değerlendirme sonucu

Önceki “100K pratik değil” özeti tek başına fazla geneldir: sentetik Fast
Removal 100K'da yaklaşık 72 saniye çalışmıştır. Asıl risk:

- mesh ve kalite kapılarına göre 50K'nın 36–214 saniye aralığına yayılması;
- güncel BOTH yolunun 10K'da FUSE'dan yaklaşık 3,5 kat yavaş olması;
- 20K güncel gerçek-model basamağının hiç ölçülmemiş olması;
- compute içi cancellation/progress bulunmamasıdır.

Bu nedenle karar “50K yasak” değil, “50K ölçümlü kapıdan sonra ve background
süreçte”dir.

---

## 5. Phase 9 hedefi

Phase 9'un tek hedefi şudur:

> Güncel `be8811a` sonrası motorun gerçek Closed ve Open meshlerde 10K→20K
> ölçeklemesini ölçmek; doğruluk, determinism, süre ve bellek kapıları yeşilse
> 50K FUSE ve ardından BOTH background kabulünü üretmek.

Phase 9 aşağıdaki soruları somut artefact ile yanıtlar:

1. Aynı model ailesi iki katına çıkarken core/operator süresi kaç kat artıyor?
2. 20K ölçümünden 50K tahmini ne kadar güvenilir?
3. FUSE ve BOTH hangi topology/quality fazında zaman harcıyor?
4. Peak bellek üçgen sayısıyla makul ölçekleniyor mu?
5. Çıktı fingerprint/report/counter değerleri tekrarlar arasında aynı mı?
6. Closed ve Open ürün yolları 50K'da topology ve kalite sözleşmesini koruyor
   mu?
7. Sonuç yalnız background mühendislik kabulü mü, yoksa ayrıca ürün içi
   progress/cancellation çalışması mı gerekiyor?

---

## 6. Kapsam dışı

Bu faz şunları sessizce içermez:

- mesh simplification sonucunu değiştiren yeni heuristic;
- serbest optimal QEM noktası veya yeni primitive;
- UV, material seam, sharp edge, thickness veya self-intersection koruması;
- non-manifold onarımı;
- LOD üretim özelliği;
- Temporary Hole Fill 50K performans kabulü;
- 100K FUSE/BOTH ürün kabulü;
- kullanıcı UI'sında progress bar veya modal/asenkron operator;
- compute içi kooperatif cancellation uygulaması;
- internetten varlık indirme, lisans şartı kabul etme veya kaynağı belirsiz
  asset'i repoya ekleme;
- Phase 6 E2b/E1 optimizasyonlarını ölçüm görmeden otomatik uygulama.

Ölçüm kırmızı çıkarsa sonuç-korumalı performans geliştirmesi ayrı dilim olur.
50K benchmark fazı algoritma değişikliğiyle aynı committe karıştırılmaz.

---

## 7. Bağlayıcı varlık ve LOD sözleşmesi

### 7.1 Zorunlu aileler

En az iki gerçek-model ailesi gerekir:

1. **Closed Organic:** tek connected component, watertight, triangulated;
2. **Open Boundary:** manifold-with-boundary, en az bir açık loop, non-manifold
   edge yok.

Üçüncü **Hard Surface** ailesi önerilir. Sharp/material seam koruması kapsam
dışı olduğundan bu aile performans ve görsel teşhis üretir; tek başına kalite
fail'i Phase 9 motor regresyonu sayılmaz.

### 7.2 Aynı aileden 10K/20K/50K

Ölçekleme karşılaştırması farklı modeller arasında yapılmaz. Her aile için aynı
kaynak mesh'ten üç sabit LOD türetilir:

| Basamak | Kabul edilen triangulated yüz sayısı |
|---|---:|
| 10K | 9.900–10.100 |
| 20K | 19.800–20.200 |
| 50K | 49.500–50.500 |

LOD üretimi VoluLithe ile yapılmaz; aksi halde benchmark kendi çıktısıyla
beslenmiş olur. Blender sürümü, modifier/decimation yöntemi, oran, triangulate
ayarları ve export komutu manifestte kayıtlı olur. Üretim deterministik değilse
çıktı SHA-256'ları canonical kimliktir.

### 7.3 Manifest

Slice 1'de izlenen küçük bir
`benchmarks/phase9/asset-manifest.json` oluşturulur. Her satır:

- aile ve LOD adı;
- yerel relatif yol;
- kaynak URL/sağlayıcı/yazar veya kullanıcı-supplied kaydı;
- lisans ve dağıtım izni;
- kaynak ve türetilmiş dosya SHA-256;
- byte, vertex ve triangulated face sayısı;
- connected component sayısı;
- boundary loop/edge sayısı;
- non-manifold edge sayısı;
- bounding box;
- üretim aracı ve exact komut/ayarlar

içerir.

Büyük mesh dosyaları Git'e alınmak zorunda değildir. Fakat manifest ve üretim
tarifi izlenir; başka checkout'ta eksik asset açık `ASSET_MISSING` sonucu
üretir, sessizce farklı dosyaya düşmez.

### 7.4 Preflight

Benchmark öncesi her LOD için:

- dosya hash'i manifestle eşit;
- yüzler üçgen;
- vertex/face değerleri finite;
- degenerate ve duplicate triangle yok;
- Closed için boundary yok ve signed volume geçerli;
- Open için manifold-with-boundary invariant'ı ve aynı loop sayısı korunmuş;
- 10K/20K/50K aynı aile ve ölçek/eksen sözleşmesini koruyor

olmalıdır. Bir LOD fail ederse tüm aile `INVALID_ASSET` olur.

---

## 8. Bağlayıcı benchmark runner sözleşmesi

### 8.1 Yeni runner

`metrics/run_high_poly_performance.py` oluşturulur. Mevcut
`run_volume_performance.py` yardımcıları yeniden kullanılabilir; eski runner'ın
Closed Volume Limit davranışı değiştirilmez.

Yeni runner en az şunları destekler:

- `--manifest` ve açık `--family`/`--lod` seçimi;
- `--mesh-type CLOSED|OPEN`;
- `--simplify-primitive FUSE|BOTH`;
- `--target-ratio 0.50`;
- Open için `--boundary-mode PRESERVE|SIMPLIFY`;
- `--warmups` ve `--repeats`;
- tek input + tek yöntem + tek boundary modu / süreç;
- output klasörü boş değilse fail-fast;
- input hash/üçgen sayısı manifest dışındaysa fail-fast.

### 8.2 Ürün-eşdeğeri ayarlar

Birincil lane add-on default'larına eşittir:

**Closed:**

- `optimization_mode=TARGET_RATIO`;
- `target_ratio=0.50`;
- `preserve_surface_shape=True`;
- `max_local_volume_drift=0.005`;
- `max_total_volume_drift=0.01`;
- `max_surface_distance_ratio=0.01`;
- `max_normal_deviation_deg=25`.

**Open:**

- `open_goal=TARGET_RATIO`;
- `target_ratio=0.50`;
- `max_open_local_displacement_ratio=0.005`;
- `max_open_total_volume_ratio=0.005`;
- `max_surface_distance_ratio=0.01`;
- `max_normal_deviation_deg=25`;
- birincil boundary lane `PRESERVE`;
- `temp_hole_fill=False`.

`SIMPLIFY` ikincil lane'dir ve yalnız PRESERVE FUSE 10K/20K yeşil olduktan
sonra açılır. Ayarlar süreyi iyileştirmek için koşular arasında gevşetilmez.

### 8.3 Kaydedilecek ölçümler

Her run artefact'ı en az şunları içerir:

- tam environment/command/commit/dirty allowlist;
- input hash, byte, vertex/triangle, topology özeti;
- import, preflight, snapshot, reference/setup, simplify, commit, operator ve
  total saniyeleri;
- `pass_seconds`, `prefix_scan_seconds`, `replay_seconds`;
- bütün `SimplifyStats` sayaçları;
- boş Blender baseline'ı, peak process working set, bundan türetilen incremental
  peak RSS ve başlangıç/bitiş available RAM;
- final mesh fingerprint ve tam report;
- final topology/boundary loop özeti;
- timeout/exit code/incomplete durumu.

Fine-grained topology/candidate/surface zamanı eklenirse instrumentation default
kapalı olur; aynı inputta instrumentation açık/kapalı çıktı fingerprint/report
eşitliği test edilir. Sayaçlar bağlayıcı, duvar-saati teşhis amaçlıdır.

### 8.4 Süreç wrapper'ı

`metrics/run_high_poly_stage.ps1` veya eşdeğer kontrollü wrapper:

- Blender'ı görünmez background süreç olarak başlatır;
- process ID üzerinden timeout uygular;
- yalnız başlattığı exact süreci sonlandırabilir;
- ara çıktıyı `*.incomplete.json` yazar, başarıda atomik final adına geçirir;
- timeout'u `INVALID_TIMEOUT` olarak kaydeder;
- timeout sonrası sonraki LOD/yönteme otomatik devam etmez;
- stdout/stderr, exit code, süre ve peak bellek örneklerini saklar.

50K bir warm-up veya measured run sırasında timeout olursa eldeki süreler
medyana katılmaz ve faz geçmez.

### 8.5 Runner testleri

Runner'ın otomatik testleri yalnız küçük sentetik fixture kullanır; hiçbir
normal test suite'i 10.001+ asset yüklemez. Testler:

- manifest/hash/count mismatch fail-fast;
- Closed/Open seçenek aktarımı;
- FUSE/BOTH rapor yöntemi;
- incomplete/final artefact;
- timeout sonucu;
- deterministic alan karşılaştırması;
- peak memory alanının varlığı;
- çıktı klasörü overwrite reddi

kapılarını içerir.

---

## 9. Uygulama dilimleri

Her dilim ayrı, bisect edilebilir commit olur. Bir dilim geçmeden sonraki ağır
LOD çalıştırılmaz.

### Dilim 0 — Preflight ve baseline dondurma

**İş:** Güncel branch/package/test durumunu yeniden doğrula; yeni kod yok.

**Kapılar:**

- tracked diff/cached diff boş;
- yalnız açık dirty allowlist (`docs/images/`) mevcut;
- Phase 8 final otomatik suite'leri geçer;
- Phase 6 baseline SHA-256 yine
  `A2D0AC28C67F7A9BB1962F8A76759A29645423F8D423668F77288DAB47E120C9`;
- Blender 5.0.1 ve kurulu VoluLithe 0.6.0 clean-start smoke geçer;
- package hash Bölüm 2.1 ile eşittir.

**Commit:** Kod değişikliği yoksa commit yok; sonuç bu belgenin uygulama
kaydına eklenir.

### Dilim 1 — Varlık manifesti ve LOD üretimi

**İş:** En az Closed Organic ve Open Boundary aileleri için provenance açık
10K/20K/50K ladder üret; manifest ve küçük preflight aracı/testi ekle.

**Kapı:** Bölüm 7'nin tamamı. Kaynağı belirsiz eski 50K meshler yalnız
diagnostic olabilir.

**Önerilen commit:** `test: define Phase 9 real-mesh benchmark assets`

### Dilim 2 — İzole yüksek-poligon runner'ı

**İş:** Bölüm 8 runner/wrapper ve yalnız küçük fixture testleri.

**Kapı:** timeout, atomik artefact, Closed/Open seçenekleri, deterministic
alanlar ve peak memory testleri geçer. Motor çıktısı değişmez.

**Önerilen commit:** `test: add isolated high-poly benchmark runner`

### Dilim 3 — 10K/20K FUSE bankı

**İş:** Her bağlayıcı ailede 10K ve 20K FUSE, önce PRESERVE Open lane.

**Koşu:** Her configuration ayrı bir Blender sürecinde 1 warm-up + 3 measured
tekrar çalışır. Aynı configuration'ın tekrarları arasında runner sahne/mesh
verisini tamamen temizler; başka aile, LOD veya yöntem yeni sürece geçer.

**Kapı:** Bölüm 10 doğruluk, gürültü, süre ve bellek kuralları. Sonuç değiştiren
kod yok; yalnız artefact ve uygulama kaydı.

**Önerilen commit:** `perf: record Phase 9 Fuse scaling baseline`

### Dilim 4 — 10K/20K Automatic/BOTH bankı

**Önkoşul:** Aynı ailede FUSE yeşil.

**İş/kapı:** Dilim 3 ile aynı; `accepted_removals + accepted_fuses ==
committed_removals`, tie sayaçları ve determinism ayrıca doğrulanır.

**Önerilen commit:** `perf: record Phase 9 Automatic scaling baseline`

### Dilim 5 — Koşullu 30K canary

Yalnız sarı aile/yöntem için çalışır. Yeşil için atlanır; kırmızı için
çalıştırılmaz. 1 warm-up + 1 measured run ile tahmin kontrol edilir. 30K gerçek
süre, 20K'dan türetilen tahminden ±%25 dışındaysa model yeniden fit edilir ve
50K izni verilmez.

**Önerilen commit:** `perf: record Phase 9 scaling canary`

### Dilim 6 — 50K background kabul

**Sıra:**

1. worst-case Closed/Open ailede FUSE, 1 warm-up + 1 canary;
2. canary hard timeout ve kalite kapılarını geçerse FUSE 3 measured tekrar;
3. FUSE kabulü bittikten sonra BOTH için aynı sıra;
4. diğer bağlayıcı aileye geçiş.

İlk 50K FUSE fail/timeout olursa hiçbir 50K BOTH çalıştırılmaz.

**Önerilen commit:** `perf: complete Phase 9 50k background acceptance`

### Dilim 7 — Karar ve sonraki geliştirme

Sonuç dört etiketten biriyle kapanır:

- `SCALING_ACCEPTED_50K_BACKGROUND`;
- `SCALING_ACCEPTED_NEEDS_INTERACTIVE_SAFETY`;
- `BLOCKED_BY_SCALING`;
- `INVALID_EVIDENCE`.

Kırmızıysa önce ölçülen hot spot seçilir. E2b/E1 veya başka optimizasyon ancak
binding sayaç/timing onu işaret ediyorsa açılır; Closed Phase 6 ve Open Phase 8
fingerprint/report baseline'ları byte-identical kalır.

50K'yı UI'da destekleme kararı istenirse progress + compute-içi cancellation
ayrı sözleşme ve ayrı fazdır.

---

## 10. Bağlayıcı 10K→20K→50K kapıları

### 10.1 Doğruluk kapısı — süreden önce

Her aile/LOD/yöntemde üç measured tekrar için:

- output fingerprint aynı;
- timing alanları hariç tam report aynı;
- timing alanları hariç bütün sayaçlar aynı;
- topology preflight geçer;
- Closed watertight, Open manifold-with-boundary kalır;
- Open PRESERVE boundary loops bit-exact kalır;
- SIMPLIFY loop sayısını korur ve her loop en az 3 vertex içerir;
- kabul edilen local/total/surface/normal değerleri limit + `1e-12` içindedir;
- NaN/Inf, crash, traceback, rollback anomaly veya plan mismatch yoktur.

Bu kapı fail ise süre iyi olsa bile daha büyük LOD'a geçilmez.

### 10.2 Ölçüm gürültüsü kapısı

Her configuration için `T10` ve `T20`, `simplify_seconds` medyanıdır.

```text
spread = (max - min) / median
```

- `spread <= 0,10`: yeşil;
- `0,10 < spread <= 0,20`: aynı bank bir kez daha izole koşulur;
- `spread > 0,20`: environment gürültülü, sonuç invalid.

Warm-up sonucu medyana katılmaz. Bilgisayarda başka render, oyun, video encode
veya ağır tarayıcı yükü varken bağlayıcı koşu yapılmaz.

### 10.3 Ölçekleme hesabı

Her aile ve yöntem ayrı hesaplanır:

```text
R20 = T20 / T10
p = ln(R20) / ln(2)
T50_tahmin = T20 * (2,5 ** p)
```

Farklı ailelerin süreleri birleştirilmez. En kötü binding aile geçişi yönetir.

### 10.4 Planlama bütçeleri

Bu değerler aynı Ryzen 5 8600G / Blender 5.0.1 makinesi içindir:

| Yöntem | 10K plan bütçesi | 20K plan bütçesi | Yeşil R20 | 50K hedef medyan |
|---|---:|---:|---:|---:|
| FUSE | ≤12 s | ≤28 s | ≤2,30× | ≤90 s |
| BOTH | ≤35 s | ≤80 s | ≤2,30× | ≤240 s |

Plan bütçesini tek başına aşmak otomatik kırmızı değildir; iyi ölçeklenen fakat
geometrik olarak pahalı bir aile sarıya düşer ve 30K canary ister.

### 10.5 Yeşil / sarı / kırmızı

**Yeşil — 50K FUSE'a izin:**

- doğruluk ve gürültü kapıları geçti;
- `R20 <= 2,30` (`p <= 1,202`);
- `T50_tahmin <= 90 s` FUSE veya `<= 240 s` BOTH;
- `incremental_peak_RSS20 / incremental_peak_RSS10 <= 2,50`;
- tahmini 50K peak RSS ≤12 GiB ve koşu başlangıcında ≥16 GiB available RAM.

**Sarı — önce 30K:**

- `2,30 < R20 <= 2,80`; veya
- süre tahmini hedefi aşıyor ama hard timeout'un altında; veya
- bellek oranı `2,50–2,80`; veya
- tahmini 50K incremental peak RSS 12–16 GiB; veya
- ölçüm spread'i ilk bankta %10–20.

**Kırmızı — 50K'ya geçme:**

- `R20 > 2,80`; veya
- FUSE `T50_tahmin > 180 s`;
- BOTH `T50_tahmin > 480 s`;
- incremental peak RSS tahmini >16 GiB veya pagefile thrash görülüyor;
- herhangi bir timeout/crash/determinism/topology/quality fail.

Yellow/red teşhis profili tek bir fazın toplam simplify süresinin >%70'ini
aldığını ve 10K→20K'da >3× büyüdüğünü gösterirse, 50K izninden önce o hot spot
için ayrı sonuç-korumalı çalışma açılır.

Kırmızı sonuç başarısız ürün anlamına gelmez; 50K kabulünden önce profil ve
sonuç-korumalı geliştirme gerektiği anlamına gelir.

### 10.6 Hard timeout'lar

Tek run için üst sınırlar:

| LOD | FUSE | BOTH |
|---|---:|---:|
| 10K | 60 s | 180 s |
| 20K | 90 s | 300 s |
| 30K | 150 s | 480 s |
| 50K | 180 s | 480 s |

Hard timeout hedef süre değildir; runaway süreci durdurur. Timeout'a ulaşan
koşu partial kabul edilemez ve otomatik sonraki basamağa geçmez.

---

## 11. Performans teşhis yönlendirmesi

Kırmızı/sarı sonuçta önce aşağıdaki ayrım yapılır:

| Belirti | Öncelikli kanıt | Olası çalışma alanı |
|---|---|---|
| `surface_gate_queries` ve surface zamanı baskın | query/rank/survivor sayaçları | Phase 6 E2b benzeri yüzey referansı katmanı |
| candidate scan zamanı ve `fuse_targets_scanned` baskın | scanned/surviving oranı, valence | candidate ordering/cache; sonuç-korumalı |
| heap pop/stale ve rebuild büyüyor | heap push/pop/stale/max/rebuild | E1/heap politikası; yalnız ölçümle |
| Open SIMPLIFY pahalı, PRESERVE yeşil | boundary removed, chord reject, loop valence | boundary-local hot path |
| BOTH pahalı, FUSE yeşil | removal/fuse plan build ve accepted partition | competing-operation duplicate work |
| setup/reference baskın | setup ve BVH build | reference construction/cache; mesh başına tek kez |
| commit baskın | commit seconds, mesh attributes | Blender bridge; core algoritmaya dokunma |
| recovery baskın | prefix/replay, rollback/status | recovery nedeni; replay sırasını değiştirme |

Duvar-saati tek başına kod değişikliği seçmez. Sayaç, flame/profile kanıtı ve
byte-identical sonuç kapısı birlikte gerekir.

---

## 12. Regresyon kapıları

Her motor değişikliği sonrası en az:

```powershell
python .\tests\test_core_fuse.py
python .\tests\test_core_fuse_performance.py
python .\tests\test_core_open_simplify.py
python .\tests\test_core_open_topology.py
python .\tests\test_core_open_hole_fill.py
python .\tests\test_core_phase8_topology.py
python .\tests\test_core_phase8_open_fuse.py
python .\tests\test_core_phase8_boundary_fuse.py
python .\tests\test_core_phase8_open_both.py
python .\tests\test_core_phase8_temp_fill_fuse.py
```

ardından bütün `tests/test_core*.py`, Blender add-on matrisleri, package build,
install/clean-start smoke ve Phase 6 baseline hash çalıştırılır.

Benchmark artefact'ı yalnız şu durumda bağlayıcıdır:

- ölçüm commit'i ve config kimliği JSON'da vardır;
- tracked worktree temizdir;
- input hash manifestle eşittir;
- aynı commit için bütün önceki LOD kapıları geçmiştir;
- performans iyileştirmesi sonrası 10K/20K ve gerekiyorsa 50K bankı baştan
  üretilmiştir.

---

## 13. Artefact yerleşimi ve aktarım

Önerilen yerleşim:

```text
benchmarks/phase9/
  asset-manifest.json              # tracked
metrics/
  run_high_poly_performance.py     # tracked
  run_high_poly_stage.ps1          # tracked
local-assets/phase9-high-poly/
  inputs/                           # ignored large assets
  evidence/<commit>/<family>/<lod>/<method>/
    environment.json
    performance.json
    performance.md
    stdout.log
    stderr.log
```

Final özet ve küçük JSON/Markdown kanıtları tracking boyutu uygunsa
`results/performance/phase9-...` altında izlenir. Büyük meshler ve ekranlar
Git'e eklenmez; transfer gerekiyorsa hash kontrollü ayrı bundle hazırlanır.

---

## 14. Uygulama kaydı

| Dilim | Durum | Commit | En büyük LOD | Sonuç | Not |
|---|---|---|---:|---|---|
| Sözleşme | Geçti | `c424a78` | — | 50K doğrudan koşu reddedildi | Phase 8 tamam; mevcut 20K güncel FUSE/BOTH kanıtı yok |
| 0 — Preflight | Geçti | — (kod değişikliği yok) | 7.000 T otomatik/perf fixture | Core 137/137; Blender ana 37/37; add-on 32/32; Fuse perf 9/9; paket ve clean-start yeşil | Baseline/package SHA eşit; 18 giriş, forbidden 0; 18,05 GiB available RAM; `docs/images/` korundu |
| 1 — Asset/LOD | Geçti | `abbb967` | 50K dosya preflight | İki aile ve altı LOD deterministik/geçerli | Closed 10.000/20.000/50.000 T; Open 9.999/19.999/49.999 T; 8/8 küçük test |
| 2 — Runner | Geçti | `fcc6bdf`, `281d526`, `536b5ec` | küçük fixture | Supervisor 7/7; asset protokolü 8/8; Blender runner 5/5 | Exact-PID run-başına timeout, retry'lı atomik final/incomplete, RSS, Closed/Open FUSE/BOTH ve determinism testli |
| 3 — FUSE 10K/20K | Geçti | `f110810` | 20K | İki aile `GREEN`; `GREEN_50K_FUSE_ALLOWED` | Closed: R20 1,104× / T50 44,565 s; Open: R20 0,924× / T50 15,237 s; bütün spread'ler <%5 |
| 4 — BOTH 10K/20K | Geçti | `32661e2` | 20K | İki aile `GREEN`; 50K BOTH yalnız 50K FUSE sonrasında açık | Closed: R20 0,744× / T50 80,171 s; Open: R20 0,793× / T50 32,898 s; bütün spread'ler <%2 |
| 5 — 30K canary | Atlandı | — | — | İki yöntem ve aile de yeşil | 30K yalnız sarı için |
| 6 — 50K kabul | Geçti | `5bf9bed` | 50K | Dört aile/yöntem çifti canary + üç measured tekrar geçti | En kötü medyan 77,233 s; en yüksek spread %0,45; en yüksek incremental RSS 234,816 MiB |
| 7 — Final karar | Tamamlandı | `5bf9bed` | 50K | `SCALING_ACCEPTED_50K_BACKGROUND` | Background mühendislik kabulü; interactive/UI ayrı progress+cancellation fazı gerektirir |

Her commit sonrası gerçek hash, input SHA, süre medyan/min/max, spread, `R20`,
`p`, `T50_tahmin`, peak RSS ve karar etiketi bu tabloya yazılır. Tahmin, eski
artefact veya hafıza gerçek ölçüm yerine kullanılamaz.

### 14.1 Dilim 0 canlı preflight kaydı — 2026-08-22

`d08bac7` HEAD üzerinde tracked/cached diff boştu; yalnız önceden var olan
`docs/images/` untracked kullanıcı verisi kaldı. Blender 5.0.1 doğrulandı ve
bank başlangıcında 31,16 GiB toplam / 18,05 GiB available fiziksel RAM ölçüldü.

- bütün `tests/test_core*.py`: 137/137;
- Blender ana koşu/operator/geometry/simplify: 16/16 + 11/11 + 9/9 + 1/1;
- add-on Fuse/Open/Phase 8 operator/UI grubu: 4/4 + 13/13 + 5/5 + 10/10;
- Blender Fuse performans matrisi: 9/9, en büyük giriş 1.280 üçgen;
- Open performans fixture üst sınırı: 7.000 üçgen;
- `tests/phase6_fuse_baseline.json` SHA-256:
  `A2D0AC28C67F7A9BB1962F8A76759A29645423F8D423668F77288DAB47E120C9`;
- tracked kaynaklardan yeniden üretilen paket: 60.752 bayt, 18 giriş,
  forbidden 0, SHA-256
  `271E9720D103CAEDAD9D31C073C5CC01CF20E3595EB8EA786680A5C583E16D85`;
- kullanıcı profilindeki kurulu `volulithe` 0.6.0 clean-start import/enable ve
  Open FUSE operator smoke: 24→18 üçgen, 3 fuse.

Bu preflight 10.001+ asset yüklemedi veya çalıştırmadı. Dilim 1 provenance ve
LOD sözleşmesi tamamlanmadan 10K/20K benchmark bankı başlatılmaz.

### 14.2 Dilim 1 asset/LOD kaydı — 2026-08-22

`abbb967` ile izlenen `benchmarks/phase9/asset-manifest.json`, provenance,
lisans kapsamı,
kaynak/arşiv SHA-256 değerleri, üretim tarifi ve altı derived artefact'ın tam
kimliğini taşır. Büyük OBJ dosyaları yalnız ignored
`local-assets/phase9-high-poly/inputs/` altındadır.

- Closed Organic `Mei Posed 001`: Free3D / `renderpeople`, Personal Use
  License; yalnız yerel dahili benchmark, derived dosyalar dağıtılmaz;
- Open Boundary `Baroque-style ornate chair`: Sketchfab / Giimann, CC BY 4.0;
  Rodin Gen-1 kaynaklı gerçek-model türevi; atıf manifestte kayıtlı;
- Closed ladder: 10.000 / 20.000 / 50.000 üçgen, her LOD tek component,
  watertight, boundary/non-manifold edge 0;
- Open ladder: 9.999 / 19.999 / 49.999 üçgen, her LOD tek component, bir adet
  3-kenarlı boundary loop, non-manifold edge 0;
- üretim Blender 5.0.1 SIMPLE subdivision/Triangulate/Collapse Decimate ile,
  Open ailede son olarak maksimum `(Z,Y,X)` centroid'li tek yüz silinerek
  yapıldı; VoluLithe kullanılmadı;
- iki tam üretimin manifest SHA-256 değeri aynı:
  `AFF82448ED4B12294397DC0FF1AC45DB82B1270AB788F6592BD6D31E58D54EDB`;
- küçük fixture runner testi 7/7; bağımsız altı-asset manifest doğrulaması
  geçti; hash/count/topology/bbox/volume ve aile scale/axis kapıları eşleşti.

Bu kayıt anında 10K/20K performans bankı kapalı tutuldu; Dilim 2
timeout/RSS/atomik artefact runner sözleşmesi tamamlanmadan açılmadı.

### 14.3 Dilim 2 izole runner kaydı — 2026-08-22

`fcc6bdf`, her Blender sürecinde tek input/aile/LOD/yöntem/boundary
configuration çalıştıran `metrics/run_high_poly_performance.py` ile onu exact
PID üzerinden yöneten `metrics/run_high_poly_stage.py` supervisor'ını ekledi.

- ürün-eşdeğeri `TARGET_RATIO=0.50` Closed/Open seçenekleri ve FUSE/BOTH aktarımı;
- manifest hash/count/topology fail-fast ve non-empty output reddi;
- fingerprint, tam report, timing dışı sayaç ve topology determinism kapıları;
- import/preflight/snapshot/setup/simplify/commit/operator/total ile
  `pass_seconds`, `prefix_scan_seconds`, `replay_seconds` kaydı;
- empty-Blender working-set baseline, peak working set, incremental peak RSS,
  pagefile/VMS ve başlangıç/bitiş available RAM kaydı;
- timeout/nonzero/missing-result durumunda yalnız `performance.incomplete.json`;
  başarıda atomik `performance.json`, `performance.md`, `environment.json`;
- 10K/20K/50K FUSE/BOTH hard timeout tablosu supervisor'da donduruldu;
- küçük worker supervisor testleri 6/6, asset protokolü 8/8, gerçek Blender
  küçük Closed FUSE + Open BOTH dahil runner testi 5/5 geçti.

İlk gerçek Closed 10K devralma denemesinde `fcc6bdf` supervisor'ının 60 saniyeyi
tek run yerine bütün 1 warm-up + 3 measured sürece uyguladığı görüldü. Deneme
`local-assets/phase9-high-poly/evidence/6233c70/mei_posed_closed/10k/FUSE-PRESERVE/`
altında yalnız `INVALID_TIMEOUT` incomplete artefact bıraktı; performans sonucu
sayılmadı ve hiçbir sonraki configuration çalıştırılmadı. `281d526`, runner'ın
her warm-up/measured run başında atomik `progress.json` heartbeat yazmasını ve
supervisor'ın hard timeout'u yalnız aktif run'a uygulamasını ekledi. Düzeltilmiş
supervisor testi 6/6 geçti; binding bank yeni commit/output kimliğiyle sıfırdan
başlatılır.

`4513266` üzerinde Closed/Open 10K FUSE configuration'ları tamamlandıktan sonra
ilk Closed 20K sırasında evidence dosyası dışarıdan okunurken Windows atomik
rename'e geçici `Access denied` verdi. Bu bir algoritma sonucu değildir:
supervisor exception ile kapandı, incomplete kaydındaki exact background PID
`29248` command line ile doğrulanıp yalnız o süreç durduruldu ve hiçbir sonraki
configuration başlamadı. `536b5ec`, atomik replace için 2 saniyelik kontrollü
retry ve her supervisor exception'ında exact child cleanup ekledi. Kilit
simülasyonu dahil supervisor kapısı 7/7 geçti. 10K sonuçları teşhis kanıtı olarak
saklandı fakat same-commit ölçekleme kuralı nedeniyle binding bank yeni temiz
commit altında 10K'dan yeniden başlatılır.

Dilim 3 için exact ilk komutlar:

```powershell
$commit = git rev-parse --short HEAD

python .\metrics\run_high_poly_stage.py `
  --manifest .\benchmarks\phase9\asset-manifest.json `
  --family mei_posed_closed --lod 10k --mesh-type CLOSED `
  --simplify-primitive FUSE --boundary-mode PRESERVE `
  --target-ratio 0.50 --warmups 1 --repeats 3 `
  --output ".\local-assets\phase9-high-poly\evidence\$commit\mei_posed_closed\10k\FUSE-PRESERVE"

python .\metrics\run_high_poly_stage.py `
  --manifest .\benchmarks\phase9\asset-manifest.json `
  --family baroque_chair_open --lod 10k --mesh-type OPEN `
  --simplify-primitive FUSE --boundary-mode PRESERVE `
  --target-ratio 0.50 --warmups 1 --repeats 3 `
  --output ".\local-assets\phase9-high-poly\evidence\$commit\baroque_chair_open\10k\FUSE-PRESERVE"
```

Her 10K configuration geçmeden aynı ailenin 20K komutu çalıştırılmaz; 20K için
yalnız `--lod` ve output segmenti `20k` yapılır. Bir timeout/fail sonrası otomatik
sonraki configuration'a geçilmez.

### 14.4 Dilim 3 FUSE ölçekleme kaydı — 2026-08-22

Bağlayıcı bank, temiz `8831e88` commit'i üzerinde her configuration için ayrı
Blender 5.0.1 sürecinde `TARGET_RATIO=0.50`, FUSE ve Open ailede `PRESERVE` ile
1 warm-up + 3 measured tekrar olarak baştan çalıştırıldı. Küçük tracked özet
`f110810` commit'inde `results/performance/phase9-fuse-scaling-8831e88.{json,md}`
olarak kaydedildi.

| Aile | T10 medyan | T20 medyan | Spread 10K / 20K | R20 | p | T50 tahmini | RSS10 / RSS20 | RSS oranı | Karar |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Closed Organic / Mei | 35,392 s | 39,085 s | %0,81 / %3,54 | 1,104× | 0,143 | 44,565 s | 55,95 / 93,73 MiB | 1,675× | GREEN |
| Open Boundary / chair | 18,298 s | 16,911 s | %4,98 / %0,72 | 0,924× | -0,114 | 15,237 s | 54,42 / 97,84 MiB | 1,798× | GREEN |

- Üç measured tekrarın output fingerprint'i, tam raporu, timing dışı sayaçları
  ve topolojisi aynıdır. Closed çıktılar tek bileşen ve watertight kaldı; Open
  çıktılarda tek üç-kenarlı boundary loop fingerprint'i bit düzeyinde korundu.
- Closed 10K ürünün total-volume kapısında 6.374 üçgende durdu; Closed 20K hedef
  10.000 üçgene ulaştı. Bu ürün-eşdeğeri davranış normalize edilmeden kaydedildi.
- En düşük koşu-başı available RAM 18 GiB üzerindeydi. 50K incremental RSS
  tahminleri Closed için 0,181 GiB, Open için 0,207 GiB kaldı.
- Bağlayıcı artefact SHA-256 değerleri sırasıyla Closed 10K
  `8B446305A20C95C74B105DFD8657743B64A9FFA4760E13AE0AE4467C65EEDB82`,
  Closed 20K `92B010D54F2BE7306D2E438244CC46BFF4C9CB85865E3B70ACDF6D1E3B310323`,
  Open 10K `2E27ACA74844510618AA7EBC0C6DE2A67FB66B1B719EC7C8121FA7F764FA10C8`
  ve Open 20K
  `0FD0193B58667BB0E94C27A5E71B9D98B01A750FBAE25AD02669B0ACE7F47945`.

İlk iki runner kusurundan kalan `6233c70` `INVALID_TIMEOUT` ve `4513266`
Windows rename-lock teşhis denemeleri bu banka dahil değildir. Sonuç
`GREEN_50K_FUSE_ALLOWED`; ancak uygulama sırası gereği önce Dilim 4 10K/20K
Automatic/BOTH bankı tamamlanır.

### 14.5 Dilim 4 Automatic/BOTH ölçekleme kaydı — 2026-08-22

Bağlayıcı bank temiz `bddbc76` commit'i üzerinde, Dilim 3 ile aynı Blender,
ürün seçeneği, süreç izolasyonu ve tekrar protokolüyle çalıştırıldı. Küçük tracked
özet `32661e2` commit'inde
`results/performance/phase9-both-scaling-bddbc76.{json,md}` olarak kaydedildi.

| Aile | T10 medyan | T20 medyan | Spread 10K / 20K | R20 | p | T50 tahmini | RSS10 / RSS20 | RSS oranı | Karar |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Closed Organic / Mei | 159,287 s | 118,514 s | %0,97 / %0,11 | 0,744× | -0,427 | 80,171 s | 52,66 / 98,27 MiB | 1,866× | GREEN |
| Open Boundary / chair | 56,328 s | 44,683 s | %1,42 / %1,80 | 0,793× | -0,334 | 32,898 s | 49,72 / 88,03 MiB | 1,771× | GREEN |

- Her measured tekrarda fingerprint, tam report, timing dışı sayaç ve topoloji
  aynıydı; `accepted_removals + accepted_fuses == committed_removals` eşitliği
  korundu. Closed watertight, Open tek üç-kenarlı boundary loop ile kaldı.
- Closed 10K total-volume kapısında 6.144 üçgende durdu; Closed 20K 10.000
  hedefe ulaştı. Bu ürün-eşdeğeri sonuç normalize edilmedi.
- Closed 10K ve Open 10K plan bütçesini, Closed 20K da plan bütçesini aştı.
  Bölüm 10.4'e göre plan bütçesi tek başına sarı/kırmızı değildir; bağlayıcı
  R20/T50/RSS ve kalite kapılarının tamamı yeşildir.
- Bağlayıcı artefact SHA-256 değerleri Closed 10K
  `42ED886AFD3FEA9806AB94241982F755DB26EC5891D400450621F19732B2D9E3`,
  Closed 20K `3209DA254D62E203DEBDFDABA10E98A0C31704FF52E590E9CAF9BFBF4EEFC031`,
  Open 10K `DAFFF5F723DC3238D82725A4B44D94523B37C67DD57A9CE30F65E402F6940059`
  ve Open 20K
  `BCF5C994E6CF1FB516F942D0465A093098088E18562245B4983BD29ED619F331`.

Sonuç `GREEN_50K_BOTH_ALLOWED_AFTER_FUSE`. İki aile ve yöntem yeşil olduğu için
Dilim 5 30K canary atlandı. Dilim 6 sırasına göre önce worst-case Closed/Open
50K FUSE canary ve kabulü tamamlanır; 50K BOTH bundan önce çalıştırılmaz.

### 14.6 Dilim 6 50K background kabulü ve final karar — 2026-08-22

50K bank temiz `9d6b554` commit'i üzerinde çalıştırıldı. Önce worst-case Closed
ailede FUSE canary ve kabul, ardından BOTH canary ve kabul tamamlandı; aynı sıra
Open ailede tekrarlandı. Her canary 1 warm-up + 1 measured, her bağlayıcı kabul
bankı ayrı süreçte 1 warm-up + 3 measured tekrar kullandı. Küçük tracked özet
`5bf9bed` commit'inde `results/performance/phase9-50k-acceptance-9d6b554.{json,md}`
olarak kaydedildi.

| Aile | Yöntem | Canary | Kabul medyanı | Min / max | Spread | Incremental peak RSS | Final üçgen | Sonuç |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Closed Organic / Mei | FUSE | 30,287 s | 30,140 s | 30,135 / 30,174 s | %0,13 | 229,105 MiB | 25.000 | PASS |
| Closed Organic / Mei | BOTH | 74,930 s | 77,233 s | 77,061 / 77,289 s | %0,30 | 229,801 MiB | 25.000 | PASS |
| Open Boundary / chair | FUSE | 30,166 s | 30,068 s | 30,060 / 30,115 s | %0,18 | 228,414 MiB | 24.999 | PASS |
| Open Boundary / chair | BOTH | 75,907 s | 74,580 s | 74,557 / 74,892 s | %0,45 | 234,816 MiB | 24.999 | PASS |

- Sekiz canary/kabul artefact'ının tamamı `passed`; timeout veya crash yok.
- Üç measured tekrarın fingerprint, tam report, timing dışı sayaç ve topolojisi
  aynı. Closed tek bileşen/watertight; Open tek bileşen, manifold-with-boundary
  ve aynı tek üç-kenarlı boundary loop fingerprint'i ile kaldı.
- BOTH sayaç eşitliği her koşuda korundu. Dört bağlayıcı koşunun tamamı 0,50
  hedefe ulaştı ve koşu başlangıcında 18 GiB üzerinde available RAM vardı.
- Open 20K tabanlı süre modeli gerçek 50K sürelerini düşük tahmin etti; gerçek
  medyanlar yine FUSE 90 s ve BOTH 240 s bağlayıcı hedeflerinin altında kaldı.
- Bağlayıcı artefact SHA-256 değerleri Closed FUSE
  `986484EDB85BEA5E894E03EDD68B696DEC0160A49FEEE51A9F623611E4B3784C`,
  Closed BOTH `0F62EAC6470AE581FA30DC51170B7CA287C8B62D5E59B115D548273557CBA345`,
  Open FUSE `97BDF7E7816D6C6B155BD88A94BCD29BA50F3346F3FA8A5955CDC1AC749E74CB`
  ve Open BOTH
  `EF8018BAB89E3B27F3DA868BE971E253C2F1DBDFDCFF0511868852D874BE4E55`.

Final etiket `SCALING_ACCEPTED_50K_BACKGROUND`. Bu, yalnız background
mühendislik kabulüdür. Uzun compute sırasında güvenilir progress ve kooperatif
cancellation bulunmadığından 50K interaktif/UI ürün kullanımı Phase 9 ile kabul
edilmiş sayılmaz; ayrı ürün-güvenliği sözleşmesi ve fazı gerekir.

---

## 15. İlk devralma komutları

```powershell
Set-Location 'G:\MyProject-G\blender-lowpoly'
git status --short --branch
git diff --cached --name-status
git diff --name-status
git log -12 --oneline --decorate

$blender = 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe'
& $blender --background --factory-startup --python-expr `
  "import bpy; print(bpy.app.version_string)"

Get-FileHash -Algorithm SHA256 `
  '.\dist\volulithe-0.6.0.zip'
```

Runner CLI ve kanıt protokolü artık testlerle dondurulmuştur. Yeni bir motor veya
runner değişikliği yapılırsa mevcut artefact kopyalanmaz; Bölüm 12 same-commit
kuralına göre gerekli 10K/20K/50K bankları yeni commit/output kimliğiyle baştan
üretilir.

---

## 16. Faz bitiş tanımı

Phase 9 ancak aşağıdakilerden biri açık kanıtla sonuçlandığında kapanır:

### Kabul

- provenance açık en az bir Closed ve bir Open ailede 10K/20K deterministik;
- bütün doğruluk ve kalite kapıları geçmiş;
- 10K→20K oranı ve 50K tahmini kaydedilmiş;
- 50K FUSE ve ardından BOTH background canary/üç tekrar tamamlanmış;
- 50K medyan, spread, peak RSS ve phase/counter kanıtı yazılmış;
- Phase 6 Closed ve Phase 8 Open baseline'ları değişmemiş;
- final etiket background scaling ile interactive safety'yi ayrı söylemiş.

### Ölçümlü durdurma

- kırmızı kapı veya timeout tam artefact ile kaydedilmiş;
- 50K'ya geçilmemiş;
- baskın hot spot sayaç/profile kanıtıyla belirlenmiş;
- sonuç-korumalı sonraki geliştirme için ayrı, dar kapsam oluşturulmuş.

Hiçbir durumda timeout, eksik hash/provenance, dirty ölçüm, farklı ailelerden
10K/20K karşılaştırması veya tek başarılı run Phase 9 kabulü sayılamaz.
