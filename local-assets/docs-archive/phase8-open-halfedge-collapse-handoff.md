# Phase 8 — Open Mesh Halfedge Collapse Sözleşmesi

**Hazırlanma tarihi:** 2026-08-22

**Durum:** Dilim 6 add-on/UI entegrasyonu `b12866e` ile geçti; Dilim 7 final kabul bekliyor

**Taban branch:** `phase7-ui-hierarchy`

**Taban commit:** `3954967` (`perf: complete Phase 6 fuse engine optimizations`)

**Önerilen uygulama branch'i:** `phase8-open-halfedge-collapse`

**Ürün dili:** UI'da `Fuse` ve `Automatic`; çekirdekte sırasıyla `FUSE` ve `BOTH`

Bu belge, Phase 7'de bilinçli olarak kapalı bırakılan Open Mesh `FUSE` ve
`BOTH` motor desteğini açmak için bağlayıcı sözleşmedir. Burada yazan davranış,
dilim sırası, kapsam dışı maddeler ve kabul kapıları birlikte değiştirilmeden
uygulanır. Bir dilimin kapısı geçmeden sonraki dilime başlanmaz.

> Güvenlik sınırı: hiçbir test, benchmark veya foreground kabulünde başlangıç
> ya da çalışma mesh'i **10.000 üçgeni aşamaz**. `animal_10044` ve bütün
> 10.001+ modeller yasaktır. Bu sözleşmenin ölçüm fixture'ları en fazla 5.120
> üçgendir; foreground fixture'ları küçük sentetik mesh'ler olacaktır.

---

## 1. Neden ayrı bir faz

Closed Mesh füzyonu bir iç kenarı çökerterek iki üçgen siler ve kapalı hacim
drift'iyle değerlendirilir. Open Mesh için aynı kodu yalnızca görünür yapmak
yeterli değildir:

1. bir sınır kenarının yalnız bir incident yüzü vardır;
2. sınır çöküşü iki değil bir üçgen siler;
3. açık mesh'in yerel kapısı ham `|dV|` değil `|dV| / (A_patch * D)` oranıdır;
4. `PRESERVE` ve `SIMPLIFY` farklı source/target uygunluğu ister;
5. Temporary Hole Fill sanal cap vertex'lerine gerçek yüzlerin bağlanmasını
   kesin olarak engellemelidir;
6. Open `BOTH`, farklı patch alanlarına ait ham hacim değişimlerini
   karşılaştıramaz.

Phase 7 yalnız UI hiyerarşisini hazırladı. Mevcut çekirdek Open Mesh'te
`FUSE`/`BOTH` isteğini güvenli biçimde `REMOVAL`'a düşürür; bu fallback Phase
8'in son entegrasyon dilimine kadar korunacaktır.

---

## 2. Değişmez ürün ve mimari kararları

### 2.1 Ana modlar ve seçenekler

`Closed Mesh` ve `Open Mesh` aynı seviyede ana modlardır. `Fuse` veya
`Automatic`, yeni bir ana mod değildir; seçili mesh tipinin ortak
`Simplification Method` seçeneğidir.

Phase 8:

- yeni bir `bpy.props` alanı eklemeyecek;
- yeni panel, ikinci Optimize düğmesi veya ikinci sonuç paneli eklemeyecek;
- mevcut tek `Optimize` eylemini ve ortak `Last Result` panelini kullanacak;
- Open Mesh seçiliyken mevcut `simplify_primitive` değerini çekirdeğe
  aktaracak;
- `Automatic` etiketini çekirdekteki mevcut `BOTH` literal'ine bağlayacak.

### 2.2 Endpoint-preserving collapse

Bu faz yalnız yönlü halfedge collapse yapar: `source -> target`. Yeni bir
optimal nokta, midpoint veya serbest QEM vertex'i üretilmez. Target koordinatı
değişmez; çıktı vertex koordinatları giriş koordinatlarının alt kümesidir.

Bu karar hem deterministik byte çıktısını hem de sınır eğrisi sözleşmesini
korur.

### 2.3 Kapalı yol dokunulmazlığı

Closed Mesh `REMOVAL`, `FUSE` ve `BOTH` seçim sırası, rejection anahtarları,
çıktı byte'ları ve raporu Phase 6 baseline'ına göre değişemez. Open'a özel
dallar `open_mode` altında kalır; kapalı hot path'e yeni sıralama veya tolerans
uygulanmaz.

### 2.4 Tek journal ve pass semantiği

Open collapse mevcut `Topology.simulate_rows()`, recovery journal,
`creation_pass_id`, candidate invalidation ve pass-end reconciliation yolunu
kullanır. Paralel ikinci bir collapse motoru yazılmaz.

---

## 3. Mevcut kod tabanı ve değişiklik noktaları

| Alan | Mevcut durum | Phase 8 kararı |
|---|---|---|
| `core/topology.py::Topology.link_condition_reason` | Tam iki incident yüz ister | Boundary-aware manifold link koşulu eklenir |
| `core/topology.py::simulate/simulate_rows` | Link koşulundan sonra yönlü çöküşü simüle eder | Tek ve iki yüzlü kenar delta'larını aynı journal ile taşır |
| `core/simplify.py::select_fuse_candidate` | Closed `evaluate_max_local_volume_drift` kullanır | Open için patch-area displacement kapısı eklenir |
| `core/simplify.py::simplify` | Open `FUSE/BOTH` isteğini `REMOVAL` yapar | Son entegrasyon diliminde fallback kaldırılır |
| `core/volume.py::OpenVolumeState` | Removal için gereken yerel ve toplam kapılar hazır | Aynı formüller Open fuse tarafından tekrar kullanılır |
| `core/hole_fill.py::simplify_with_temporary_fill` | Filled rotayı zorla `REMOVAL` yapar | Sanal vertex filtresi sonrası istenen primitive aktarılır |
| Add-on adapter/UI | Open yöntemi görünür ama `REMOVAL` normalize edilir | Son dilimde gerçek değer aktarılır; hiyerarşi değişmez |

`FusePlan.local_displacement_ratio` alanı zaten vardır. Phase 8 yeni ve
paralel bir rapor alanı açmak yerine bu alanı Open planlarda gerçek değerle
doldurur.

---

## 4. Boundary-aware link condition

### 4.1 Tanımlar

Yönlü aday `s -> t` için:

- `F(e)`: `(s,t)` kenarının canlı incident yüzleri;
- `N(s)`, `N(t)`: canlı vertex komşuları;
- `L(e)`: `F(e)` yüzlerindeki `s,t` dışındaki karşı vertex'ler;
- `B(v)`: vertex'in canlı bir tek-yüzlü kenara incident olması.

Her durumda önce source/target canlılığı, kenar varlığı, duplicate/degenerate
yüz ve manifold invariant'ları doğrulanır.

### 4.2 İç kenar

`|F(e)| == 2` ise mevcut link koşulu korunur:

```text
N(s) ∩ N(t) == L(e)
```

Ek Open kuralı: `B(s) && B(t)` olan iki-yüzlü bir iç kenar
`topology_boundary_bridge` ile reddedilir. Bu kenarı çöktürmek iki ayrı sınır
parçasını sıkıştırabilir veya bir delik döngüsünü pinch edebilir.

Geçerli iç kenar çöküşü tam iki üçgen silmelidir.

### 4.3 Sınır kenarı

`|F(e)| == 1` ise aday yalnız şu koşulların tümünde topolojik olarak geçerlidir:

```text
B(s) && B(t)
N(s) ∩ N(t) == L(e)
```

Bu eşitlik üç kenarlı bir boundary loop'un iki kenara çökmesini doğal olarak
reddeder: silinmiş üçgenin üçüncü boundary vertex'i ortak komşu olarak kalır
ama `L(e)` içinde değildir.

Geçerli sınır kenarı çöküşü tam bir üçgen silmelidir. Sınır loop sayısı
değişemez; loop'lar birleşemez, bölünemez veya iki kenarlı olamaz.

### 4.4 Açıkça reddedilen durumlar

- incident yüz sayısı 0 veya 2'den büyük;
- boundary source'tan interior target'a çöküş;
- iki boundary vertex arasındaki iki-yüzlü interior edge;
- adjacent olmayan boundary vertex'e target;
- duplicate face, degenerate face veya non-manifold edge üreten delta;
- loop birleştiren, bölen ya da üçten az vertex'e indiren delta;
- Temporary Fill'de source veya target'ın sanal vertex olması.

Rejection nedenleri kararlı ve primitive-prefix sözleşmesine uygun olmalıdır.
Yeni nedenler en az `topology_boundary_bridge`, `boundary_target` ve
`virtual_fuse_endpoint` ayrımını sağlamalıdır; kesin adlar Dilim 1'de testle
dondurulur.

---

## 5. Boundary mode source/target sözleşmesi

### 5.1 `PRESERVE`

- Boundary vertex hiçbir zaman source olamaz.
- Interior source, geçerli bir iki-yüzlü kenarda interior veya boundary
  target'a çöktürülebilir.
- Başlangıç boundary loop vertex ID sırası ve koordinatları çıktıdaki
  karşılıklarıyla bit-identical kalır.
- Boundary edge seti ve loop sayısı değişmez.
- `boundary_removed_count == 0` ve
  `boundary_locked_count == boundary_vertex_count` kalır.

### 5.2 `SIMPLIFY`

`PRESERVE` adaylarına ek olarak boundary source yalnız canlı boundary loop'taki
iki doğrudan komşusundan birine, tek-yüzlü boundary edge üzerinden
çöktürülebilir.

Her boundary fuse adayı mevcut boundary chord kapısından geçer. Ölçüm, source
noktasının diğer iki boundary komşusunu birleştiren doğru parçasına uzaklığıdır
ve `max_boundary_distance_ratio * initial_bbox_diagonal` sınırını aşamaz.

Sonuçta:

- boundary koordinatları hâlâ giriş vertex'lerinin alt kümesidir;
- loop sayısı korunur;
- her loop en az üç vertex taşır;
- kabul edilen her sınır fuse'u rapordaki `boundary_removed_count` değerini bir
  artırır;
- bir boundary fuse tam bir üçgen azaltır.

---

## 6. Open displacement ve toplam bütçe

### 6.1 Yerel kapı

Open removal ile aynı boyutsuz oran kullanılır:

```text
r_local = |dV| / (A_patch * D)
```

- `A_patch`, source'un **değişiklik öncesi** canlı one-ring yüzlerinin toplam
  alanıdır ve aday başına bir kez hesaplanır;
- `D`, başlangıç bounding-box diagonal değeridir;
- kabul koşulu mevcut tolerans sözleşmesiyle
  `r_local <= max_open_local_displacement_ratio` olur;
- kabul edilen değer `FusePlan.local_displacement_ratio` ve ardından
  `report.open_max_local_displacement_ratio` içine akar.

Open doğrudan rotasında `evaluate_max_local_volume_drift()` çağrısı fuse için
yasaktır; `OpenVolumeState.evaluate_local_displacement()` kullanılmalıdır.

### 6.2 Toplam kapı

Mevcut journal otoritesi değişmez:

```text
r_total = |Σ dV_committed| / (A0 * D)
```

Candidate seçiminden sonra ve commit'ten önce
`max_open_total_volume_ratio` kontrol edilir. Pass sonunda full-mesh
reconciliation yapılır. Recovery/rollback sonrası sayaç ve rapor yalnız kalıcı
commit'leri yansıtır.

### 6.3 Candidate sırası

Closed candidate key byte-identical kalır. Open FUSE yönlü adayları şu sabit
sırayla karşılaştırılır:

1. yerel displacement ratio'nun mevcut deterministik tolerance bucket'ı;
2. directional QEM maliyeti;
3. target vertex ID;
4. mevcut outer traversal'daki source vertex ID.

Ham `|dV|` Open seçim anahtarı olamaz; farklı patch alanları arasında anlamlı
bir karşılaştırma değildir.

---

## 7. Open `BOTH` / Automatic sözleşmesi

Her source için Removal ve Fuse ayrı ayrı planlanır; birinin reddi diğerini
reddetmez. Her ikisi geçerliyse:

1. toplam budget admissibility mevcut prospective-delta kontrolüyle yapılır;
2. `local_displacement_ratio` değerleri aynı boyutsuz tolerance bucket'ında
   karşılaştırılır;
3. daha düşük bucket kazanır;
4. eşit bucket'ta mevcut ürün kararı korunur: Fuse kazanır ve
   `fuse_tie_wins` artar.

Open BOTH kesinlikle ham `abs(delta_volume)` ile Removal/Fuse seçemez. Global
çıktının tek başına yalnız FUSE veya yalnız REMOVAL'dan her fixture'da daha iyi
olacağı iddia edilmez; greedy aday etkileşimi nedeniyle bağlayıcı olan şey
source başına yukarıdaki seçim semantiği, deterministik çıktı ve bütün
kapıların korunmasıdır.

Rapor:

- `simplify_primitive == "FUSE"` veya `"BOTH"` gerçek isteği yansıtır;
- `accepted_fuses` yalnız kalıcı fuse commit'lerini sayar;
- `accepted_removals` yalnız kalıcı cavity removal commit'lerini sayar;
- `fuse_tie_wins` yalnız gerçekten kazanıp commit edilen eşitlikleri sayar;
- rejection anahtarları mevcut `fuse:` / `removal:` prefix sözleşmesini korur.

---

## 8. Temporary Hole Fill sözleşmesi

Mode B, sanal cap ile kapatılmış mesh üzerinde mevcut closed-volume yolunu
kullanmaya devam eder; bu rota Open direct displacement formülüne çevrilmez.
Değişiklik yalnız primitive güvenliği ve aktarımıdır.

### 8.1 Endpoint filtresi

Her fuse planı için commit öncesi:

```text
source < real_vertex_count
target < real_vertex_count
```

olmalıdır. Virtual vertex source olamaz, target olamaz ve gerçek bir yüz sanal
vertex'e rewired edilemez. Mevcut `locked` maskesi korunur; cap vertex'leri ve
gerçek boundary vertex'leri source olarak kilitlidir.

Gerçek interior source'un gerçek boundary target'a çökmesi, closed link
koşulu ve bütün kalite/yüzey/hacim kapıları geçiyorsa mümkündür; cap yüzleri
değişemez.

### 8.2 Strip invariants

- virtual triangle dizisi ve sayısı simplify boyunca aynen kalır;
- `strip_virtual_geometry()` eksiksiz başarıyla çalışır;
- çıktı yalnız gerçek vertex/triangle indeksleri içerir;
- rapor başlangıç ve sonuç sayılarını kullanıcının gerçek mesh'ine göre verir;
- Mode B fallback davranışı (`sheet_like_input`, büyük/uygunsuz loop) mevcut
  anlamını korur;
- final entegrasyona kadar Mode B `REMOVAL` pin'i kaldırılmaz.

---

## 9. Ölçülmüş başlangıç tabanı

2026-08-22'de `3954967` üzerinde, yalnız küçük sentetik fixture'larla canlı
ölçüm yapıldı. Sayılar yönlü `source -> target` aday sayılarıdır.

| Fixture | V | T | Boundary V/E | Mevcut iki-yüzlü kabul | Yeni interior kabul | Yeni boundary kabul | Boundary bridge ret | PRESERVE uygun | SIMPLIFY uygun |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `flag_grid(8,6)` | 63 | 96 | 28 / 28 | 260 | 256 | 56 | 4 | 210 | 312 |
| `open_cylinder(12,4)` | 60 | 96 | 24 / 24 | 264 | 264 | 48 | 0 | 216 | 312 |
| `sphere_with_holes(2,1)` | 162 | 319 | 3 / 3 | 954 | 954 | 0 | 0 | 943 | 954 |

`sphere_with_holes(2,1)` sınırının üç kenarlı olması nedeniyle yeni boundary
kabul sayısının 0 olması beklenen güvenlik sonucudur. `flag` üzerindeki 4 yönlü
bridge reddi, iki boundary vertex'i bağlayan interior edge'leri bilinçli olarak
mevcut kabul kümesinden çıkarır.

Phase 7/6 kapanış tabanı:

- Core Fuse: 12/12;
- Open Simplify: 14/14;
- Open Topology: 11/11;
- Phase 6 performance: 10/10;
- Blender Fuse: 4/4;
- Blender Open: 13/13;
- UI hierarchy: 10/10;
- Phase 6 baseline SHA-256:
  `A2D0AC28C67F7A9BB1962F8A76759A29645423F8D423668F77288DAB47E120C9`;
- en büyük mevcut otomatik fixture: 5.120 üçgen;
- Phase 7 foreground başlangıç/çalışma üst sınırı: 324 üçgen.

Bu değerler Dilim 0'da yeniden ölçülüp uygulama kaydına yazılmadan motor kodu
değiştirilemez.

---

## 10. Uygulama dilimleri ve kabul kapıları

Her dilim mümkünse bağımsız commit olur. Commit yalnız o dilimin açıkça
seçilmiş dosyalarını içerir; kullanıcı değişiklikleri resetlenmez, stashlenmez
ve topluca stage edilmez.

### Dilim 0 — Canlı preflight ve baseline

**İş:**

- live `git status`, cached/unstaged/untracked sınırları ve Phase 5/6/7
  commit'leri doğrulanır;
- Phase 6 baseline dosya hash'i doğrulanır;
- yukarıdaki candidate probu yeniden çalıştırılır;
- bütün başlangıç mesh'lerinin üçgen sayısı komuttan önce loglanır ve
  `<= 10.000` assert edilir.

**Kapı:** Bölüm 9 baseline testlerinin tamamı geçer; kullanıcı dosyaları aynı
staged/unstaged sınırda kalır.

**Önerilen commit:** Kod değişikliği yoksa commit yok; yalnız ölçüm kaydı handoff
commit'ine eklenebilir.

### Dilim 1 — Boundary-aware topology

**İş:**

- Bölüm 4 link condition uygulanır;
- tek-yüzlü delta için removed/rewired/new face semantiği doğrulanır;
- yeni rejection nedenleri testle dondurulur;
- simplifier'daki Open fallback henüz kaldırılmaz.

**Yeni testler:**

- interior edge, boundary edge, boundary bridge ve üç-edge loop tablo testi;
- her geçerli boundary yönünde `simulate()` / `simulate_rows()` eşliği;
- bir boundary fuse'un tam 1, interior fuse'un tam 2 üçgen azaltması;
- duplicate/degenerate/non-manifold adversarial vakalar;
- snapshot/restore ve invariant parity.

**Kapı:** Yeni topology testleri + Open Topology 11/11 + Core Fuse 12/12.

**Önerilen commit:** `feat: add boundary-aware halfedge topology`

### Dilim 2 — Open interior Fuse, `PRESERVE`

**İş:**

- Open fuse planı yerel patch-area displacement kapısını kullanır;
- boundary source kilitli kalır;
- interior source -> geçerli interior/boundary target desteği açılır;
- candidate ordering Bölüm 6.3'e bağlanır;
- yalnız doğrudan çekirdek test yüzeyinde çalışır; add-on hâlâ Removal yollar.

**Kapı:**

- düz ve eğri açık fixture'da en az bir gerçek fuse commit'i;
- local ve total Open budget sınırları `+1e-12` toleransı içinde;
- boundary loop ID/koordinatları bit-identical;
- iki ardışık koşuda vertex/triangle bytes ve rapor eşit;
- Closed Phase 6 baseline byte-identical.

**Önerilen commit:** `feat: support open interior fuse with preserved boundaries`

### Dilim 3 — Boundary Fuse, `SIMPLIFY`

**İş:**

- yalnız adjacent boundary target uygunluğu;
- chord gate;
- tek-triangle delta muhasebesi;
- loop minimumu, split/merge korumaları;
- boundary rapor sayaçları.

**Kapı:**

- `flag_grid` ve `open_cylinder` üzerinde sınır fuse commit'i görülür;
- tight chord limit adayı reddeder, relaxed limit kabul eder;
- loop sayısı sabit, her loop uzunluğu >= 3;
- çıktı boundary koordinatları giriş koordinatlarının alt kümesi;
- üç-edge hole üzerinde boundary fuse sayısı 0;
- Open REMOVAL baseline byte-identical.

**Önerilen commit:** `feat: simplify open boundaries with halfedge collapse`

### Dilim 4 — Open Automatic / `BOTH`

**İş:** Bölüm 7 winner semantiği, cache invalidation, tie raporu ve primitive
prefix'leri uygulanır.

**Kapı:**

- Removal-wins, Fuse-wins ve exact-bucket-tie sentetik testleri;
- tie'da Fuse commit'i ve `fuse_tie_wins == 1`;
- ham `|dV|` ile ters sonuç verecek farklı patch-area fixture'ı;
- iki koşuda bit-identical çıktı/rapor;
- `accepted_removals + accepted_fuses` yalnız kalıcı journal girişleriyle eşit;
- Closed BOTH baseline byte-identical.

**Önerilen commit:** `feat: add automatic primitive selection for open meshes`

### Dilim 5 — Temporary Hole Fill Fuse güvenliği

**İş:** Bölüm 8 endpoint filtresi uygulanır; güvenli olduktan sonra Mode B'nin
zorunlu `REMOVAL` pin'i kaldırılıp `FUSE/BOTH` aktarılır.

**Kapı:**

- virtual source ve virtual target doğrudan adversarial testleri reddedilir;
- bütün virtual face/index dizileri simplify öncesi/sonrası aynı;
- strip sonrası sanal indeks yok;
- küçük holed sphere üzerinde FUSE ve BOTH deterministik çalışır;
- sheet ve oversized-loop fallback'leri değişmez;
- mevcut Open Hole Fill testlerinin tamamı geçer.

**Önerilen commit:** `feat: enable safe fuse in temporary hole fill`

### Dilim 6 — Add-on ve UI entegrasyonu

**İş:**

- Open `to_options()` / adapter artık `simplify_primitive` değerini
  `REMOVAL`'a normalize etmez;
- çekirdekteki geçici Open fallback kaldırılır;
- Open Method selector `Remove`, `Fuse`, `Automatic` seçeneklerini gerçek
  motora yollar;
- tek Optimize ve ortak Last Result yapısı değişmez;
- sürüm yalnız burada, paketleme politikası gerektiriyorsa `0.6.0` yapılır.

**Kapı:**

- stateless `mesh_type` facade ve legacy bool round-trip;
- Closed/Open mod değişiminde yöntem değeri korunur;
- UI source audit: tek operator-owned call-to-action;
- result panelde gerçek primitive ve fuse sayaçları görünür;
- register/unregister/re-register temiz;
- UI hierarchy 10/10, Blender Fuse 4/4, Blender Open 13/13 ve yeni Open Fuse
  operator testleri geçer.

**Önerilen commit:** `feat: expose fuse and automatic for open meshes`

### Dilim 7 — Kapanış, paket ve foreground kabul

**İş:** Tam regresyon, kontrollü performans ölçümü, kurulu paket doğrulaması,
foreground Blender kabulü, ekran kanıtları ve bu belgenin uygulama kaydı.

**Kapı:** Bölüm 11'in tamamı geçmeden faz bitmiş sayılamaz.

**Önerilen commit:** `test: complete Phase 8 foreground acceptance`

---

## 11. Bağlayıcı final kabul matrisi

### 11.1 Otomatik çekirdek kapıları

- Phase 5 Removal baseline: tüm 9 fixture byte-identical;
- Phase 6 Fuse/Both baseline: tüm 11 fixture byte-identical ve hash aynı;
- Core Fuse 12/12;
- Core Fuse Performance 10/10;
- Open Simplify 14/14;
- Open Topology 11/11;
- Open Hole Fill mevcut suite'in tamamı;
- yeni Phase 8 topology/fuse/both/temp-fill suite'lerinin tamamı;
- bütün sonuçlarda manifold-with-boundary invariant'ları;
- kabul edilen local/total budget değerleri limit + `1e-12` içinde;
- tekrar koşularında byte-identical mesh ve eşit rapor.

### 11.2 Performans koruması

- Closed Phase 6 query-reduction kapısı korunur;
- Closed no-surface candidate scan ratio'ları Phase 6 sözleşmesine göre
  regresyon göstermez;
- Open ölçümleri ayrı raporlanır: topology, candidate scan, surface query,
  commit/recovery;
- hiçbir performans kapısı sonuç digest'inden taviz vermez;
- fixture üçgen sayısı her koşu öncesi yazdırılır ve 10.000 üstünde koşu
  fail-fast olur.

Phase 8 bir performans optimizasyon fazı değildir. Ölçüm ciddi bir yeni hot spot
gösterirse düzeltme ayrı ve sonuç-korumalı bir dilim olur; E2b/E1 çalışmaları
bu sözleşmeye gizlice alınmaz.

### 11.3 Blender arka plan kabulü

- mevcut Blender Fuse 4/4;
- mevcut Blender Open 13/13;
- yeni Open FUSE ve Automatic operator vakaları;
- PRESERVE ve SIMPLIFY rapor/sınır kontrolleri;
- Temporary Fill FUSE/BOTH;
- Undo, aktif obje/mode ve seçim restorasyonu;
- kurulu paketten import, enable, clean-start register.

### 11.4 Foreground Blender kabulü — zorunlu

Foreground kabul tamamlanmadan Phase 8 bitmiş değildir. Kabul kurulu paket
üzerinde, yeni bir Blender sürecinde yapılır.

En az şu görsel/işlevsel matris çalıştırılır:

1. Closed Mesh ekranında Remove/Fuse/Automatic ve tek Optimize;
2. Open Mesh `PRESERVE + Fuse` ile başarılı gerçek fuse ve ortak Last Result;
3. Open Mesh `SIMPLIFY + Fuse` ile boundary removed sayacı > 0;
4. Open Mesh `Automatic` ile gerçek primitive/sayaç raporu;
5. Temporary Hole Fill + Fuse veya Automatic başarılı strip;
6. dar panelde üst kontroller, Optimize ve aşağı kaydırılmış Last Result;
7. Undo sonrası kaynak mesh ve UI ayarlarının beklenen durumu;
8. kapatıp açılan Blender'da eklentinin enabled ve clean register olması.

Her adımda başlangıç ve en yüksek çalışma üçgen sayısı kayda yazılır. Kanıt
ekran görüntüleri `local-assets/docs-archive/phase8-evidence/` altında tutulur;
10.000 üstü hiçbir asset yüklenmez veya çalıştırılmaz.

### 11.5 Paket kabulü

- paket yalnız izlenen kaynaklardan üretilir;
- archive içinde test, cache, evidence veya `local-assets` bulunmaz;
- manifest/sürüm/add-on module adı tutarlı;
- kullanıcı profilindeki legacy add-on alias çakışması yok;
- fresh Blender process içinde import + enable + operator smoke geçer.

---

## 12. Kapsam dışı

Phase 8 aşağıdakileri yapmaz:

- yeni simplification primitive'i veya serbest optimal QEM noktası;
- mesh tipini otomatik algılama veya UI ana modunu otomatik değiştirme;
- self-intersection, thickness, UV, material seam veya sharp-edge koruma;
- non-manifold girişleri onarma;
- boundary loop birleştirme, bölme veya hole closing;
- LOD zinciri;
- Phase 6 E2b/E1 genel performans katmanları;
- Phase 7 panel hiyerarşisini yeniden tasarlama;
- yeni kullanıcı-visible engine/feature flag'i;
- 10.001+ triangle asset üzerinde benchmark veya kabul.

Bu ihtiyaçlardan biri uygulama sırasında zorunlu görünürse faz sessizce
genişletilmez; sözleşme değişikliği ve ayrı kullanıcı kararı gerekir.

---

## 13. Uygulama kaydı

| Dilim | Durum | Commit | Ölçülen sonuç | Foreground | Not |
|---|---|---|---|---|---|
| Sözleşme | Geçti | `bcc000c` | 3 küçük fixture candidate probu; max 319 T | Gerekmez | 646 satır; motor değişikliği yok |
| 0 — Preflight | Geçti | — (kod değişikliği yok) | Core Fuse 12/12; Open Simplify 14/14; Open Topology 11/11; Open Hole Fill 7/7; Phase 6 performance 10/10; baseline SHA-256 eşit; candidate probu birebir; max 5.120 T | Gerekmez | `phase8-open-halfedge-collapse`; Closed scan ratio 1,613–1,742x; query reduction %75,00–83,28; `docs/images/` untracked sınırı korundu |
| 1 — Topology | Geçti | `343ea5a` | Phase 8 Topology 7/7; Open Topology 11/11; Core Fuse 12/12; max 319 T | Gerekmez | 104 boundary yönünde row/full parity ve bağımsız apply invariant'ı; 4 bridge + yönlü `boundary_target` reddi donduruldu |
| 2 — PRESERVE Fuse | Geçti | `eb2ae88` | Phase 8 Open Fuse 4/4; Core Fuse 12/12; Open Simplify 14/14; Phase 6 performance 10/10 ve baseline hash eşit; max 5.120 T | Gerekmez | Flag ve cylinder 96→66 T, 15'er fuse; boundary döngüleri bit-exact, deterministic mesh/report; local/total bütçe kapıları geçti |
| 3 — SIMPLIFY Fuse | Geçti | `efbca6c` | Phase 8 Boundary Fuse 5/5; Phase 8 Preserve Fuse 4/4; Open Simplify 14/14; Core Fuse 12/12; max 319 T | Gerekmez | Relaxed: flag 96→48 T / 18 boundary fuse, cylinder 96→47 T / 17; tight curved cylinder 0 boundary fuse; 3-edge hole 0; Removal baseline byte-identical |
| 4 — Automatic | Geçti | `0f03461` | Phase 8 Open BOTH 6/6; Boundary Fuse 5/5; Core Fuse 12/12; Phase 6 performance 10/10 ve Closed baseline byte-identical; max 5.120 T | Gerekmez | Flag: 2 removal + 31 fuse / 8 tie; cylinder: 33 fuse / 4 tie; raw `|dV|` ters fixture'ında normalize oran kazandı; kalıcı journal sayaçları eşit |
| 5 — Temporary Fill | Geçti | `d7e31c7` | Phase 8 Temp Fill Fuse 4/4; Open Hole Fill 7/7; Open BOTH 6/6; Phase 6 performance 10/10 ve Closed baseline byte-identical; max 5.120 T | Gerekmez | 2-hole sphere 318→222 T; FUSE/BOTH 48'er fuse, BOTH 17 tie; 6 cap yüzü strip'e kadar aynı; virtual source/target reddi ve sanal indeks temizliği geçti |
| 6 — Add-on/UI | Geçti | `b12866e` | UI hierarchy 10/10; Blender Fuse 4/4; Blender Open 13/13; Phase 8 Open operator 5/5; max 319 T | Gerekmez | Open selector gerçek FUSE/BOTH aktarır; method round-trip korunur; tek Optimize + ortak Last Result; sürüm/paket adı 0.6.0 |
| 7 — Final kabul | Geçti | `9d56465` | Core 137/137; Blender ana koşu 16/16, operator 11/11, geometry 9/9, simplify 1/1; add-on grubu 32/32; Fuse performance 9/9 kayıt; Open performance geçti; max otomatik/perf fixture 7.000 T | Geçti — kurulu 0.6.0 ile 1500x900 + 850x900, 14 ekran, max çalışma 324 T, tek Undo | `bd605c2` 10k güvenlik düzeltmesi dahil; clean-start enabled/import/operator smoke geçti; ZIP 60.752 bayt, 18 girdi, forbidden 0; SHA-256 `271E9720D103CAEDAD9D31C073C5CC01CF20E3595EB8EA786680A5C583E16D85` |

Her commit sonrası bu tablo gerçek commit hash'i, test sayısı, süre/ratio,
fixture üçgen üst sınırı ve foreground sonucu ile güncellenir. Tahmini veya
hafızadan yazılmış değer kabul kanıtı değildir.

Final foreground kanıtı `installed-wide.json` ve `installed-narrow.json`
dosyalarında, ekran görüntüleriyle birlikte
`local-assets/docs-archive/phase8-evidence/` altında tutulur. İki gerçek Blender
5.0.1 süreci de kullanıcı profilindeki kurulu
`volulithe` 0.6.0 paketini kullandı. Her koşuda:

- yöntem etiketleri `Remove Vertex`, `Fuse`, `Automatic` olarak doğrulandı;
- PRESERVE Fuse 96→66 T / 15 fuse / 0 boundary removal;
- SIMPLIFY Fuse 96→47 T / 33 fuse / 17 boundary removal ve iki geçerli döngü;
- Automatic 96→47 T / 2 removal / 32 fuse / 7 tie;
- Temporary Fill Automatic 318 T + 6 sanal T = 324 çalışma T,
  222 final T / 48 fuse ve sanal strip doğrulaması;
- tek gerçek UI-event operator çağrısından sonra tek Undo; geometri, shared-data
  bağlantısı ve UI ayarları geri yüklendi.

Kurulu paket fresh-process doğrulamasında başlangıçta enabled bulundu; gerçek
Open Fuse smoke 24→18 T / 3 fuse ile geçti, disable/re-enable ve preference save
temiz tamamlandı. Legacy `blender_lowpoly` alias'ı kullanıcı profilinde yoktu.
Closed Phase 6 baseline SHA-256 değeri
`A2D0AC28C67F7A9BB1962F8A76759A29645423F8D423668F77288DAB47E120C9`
olarak byte-identical kaldı; son izole taramalarda closed scan ratio aralığı
1,619–1,770x, query reduction aralığı %75,00–83,28 idi.

---

## 14. Devralma komut özeti

```powershell
Set-Location 'G:\MyProject-G\blender-lowpoly'
git status --short --branch
git diff --cached --name-status
git diff --name-status
git log -8 --oneline --decorate

# Önce küçük fixture testleri; her runner kendi mesh boyutunu assert/log etmeli.
python .\tests\test_core_fuse.py
python .\tests\test_core_open_simplify.py
python .\tests\test_core_open_topology.py
python .\tests\test_core_open_hole_fill.py
python .\tests\test_core_fuse_performance.py
```

Blender binary yolu canlı ortamdan doğrulanır; eski bir varsayım kopyalanmaz.
Foreground kabul arka plan komutuyla ikame edilemez.

---

## 15. Faz bitiş tanımı

Phase 8 ancak aşağıdakilerin tamamı doğruysa tamamlanır:

- Open Mesh `Fuse` ve `Automatic` gerçek motor yollarını çalıştırır;
- `PRESERVE`, `SIMPLIFY`, direct Open ve Temporary Fill sözleşmeleri geçer;
- Closed ve Open Removal baseline'ları değişmez;
- bütün otomatik, performans, paket ve fresh-process kapıları geçer;
- foreground Blender matrisi ölçülmüş ve kanıtlanmıştır;
- hiçbir koşuda 10.000 üstü başlangıç/çalışma mesh'i kullanılmamıştır;
- uygulama kaydı gerçek commit ve ölçümlerle doldurulmuştur;
- kullanıcıya ait kapsam dışı dosyalar resetlenmemiş, stashlenmemiş veya stage
  edilmemiştir.
