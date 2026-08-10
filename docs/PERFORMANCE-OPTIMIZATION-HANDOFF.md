# Performans Optimizasyonu Handoff — Blender Low-Poly Mesh Optimizer

> **Kanonik performans devam belgesi.** Yeni bir mühendis veya AI oturumu,
> hızlandırma çalışmasına başlamadan önce bu belgenin tamamını ve kökteki
> [`HANDOFF.md`](../HANDOFF.md) dosyasını okumalıdır.
>
> Son güncelleme: 2026-08-10

## 1. Amaç ve sınırlar

Amaç, özellikle gereksiz düzlemsel gridlerle yoğunlaştırılmış kapalı mesh'lerde
`VOLUME_LIMIT` sadeleştirmesinin çalışma süresini düşürmektir. İlk hedef,
ölçülen yaklaşık `O(N^1.5)` davranışını, sonuç sözleşmesini bozmadan
`O(N log N)` seviyesine yaklaştırmaktır.

Bu performans çalışması aşağıdaki ürün davranışlarını değiştirmemelidir:

- `VOLUME_LIMIT`, üçgen hedefini kullanmaz; yalnız yapısal topoloji/dejenere
  kontrolleri ve tek yönlü minimum korunan hacim tabanını uygular.
- Varsayılan `minimum_retained_volume_ratio = 0.90` kalır.
- `TARGET_RATIO` modundaki normal flip, üçgen kalitesi, yerel/toplam hacim,
  yüzey mesafesi ve normal sapması kapıları korunur.
- Aktif mesh yalnız başarı sonunda tek seferde commit edilir; exception veya
  iptalde Blender mesh'i değişmez.
- İşlem tek Blender Undo adımıdır ve shared mesh data kullanan kardeş obje
  değiştirilmez.
- Girdi/çıktı kapalı, yönlendirilmiş, üçgen 2-manifold olmalıdır.
- QEM geometrik maliyeti birinci öncelik olmaya devam eder. Performans için
  daha yüksek geometrik maliyetli aday gizlice öne alınmamalıdır.

## 2. Depo ve çalışma ağacı durumu

Belge yazılırken doğrulanan durum:

| Alan | Değer |
|---|---|
| Repo | `G:\MyProject-G\blender-lowpoly` |
| Branch | `main` |
| HEAD | `fde0ddd` |
| Blender | `5.0.1` |
| Python / NumPy | `3.11.13` / `1.26.4` |
| İşletim sistemi | Windows 11 Pro `10.0.26200` |
| CPU | AMD Ryzen 5 8600G, 6 çekirdek / 12 logical |
| RAM | 31.2 GB |
| Kurulu eklenti | `blender_lowpoly` v0.2.0, etkin |

**Önemli:** Çalışma ağacı temiz değildir. Dilim 7, v0.2 hacim modu, normal-tie
düzeltmesi, testler, örnek OBJ'ler ve paketleme dosyaları henüz `fde0ddd`
üzerindeki çalışma ağacındadır. Kullanıcı değişikliklerini koru; `git reset`,
`git checkout --` veya toplu geri alma kullanma. Önce `git status --short` ve
ilgili diff'i incele.

## 3. Doğrulanmış performans tabanı

### 3.1 Test modelleri

Dosya adındaki sayı gerçek üçgen sayısıdır:

| Dosya | Vertex | Üçgen | Yüz başına grid kenarı |
|---|---:|---:|---:|
| `closed_cube_108_triangles.obj` | 56 | 108 | 3 |
| `closed_cube_972_triangles.obj` | 488 | 972 | 9 |
| `closed_cube_10092_triangles.obj` | 5,048 | 10,092 | 29 |

Her model altı düzlemsel yüzün düzenli gridle gereksiz yere bölünmüş kapalı bir
küpüdür. Teorik minimal sonuç 12 üçgendir.

### 3.2 Ölçüm protokolü ve sonuç

- Kurulu v0.2.0 eklenti kullanıldı.
- `Optimization Goal = VOLUME_LIMIT`.
- `Minimum Retained Volume = 0.90`.
- Her dosya üç kez çalıştırıldı; tabloda medyan süre vardır.
- `core_seconds`, yalnız `simplify()` süresidir.
- `operator_seconds`, preflight, snapshot, simplify ve commit toplamıdır.
- Blender açılış süresi dahil değildir; OBJ import süreleri 5 ms altındadır.

| Başlangıç | Sonuç | Kabul edilen collapse | Korunan hacim | Core | Operatör |
|---:|---:|---:|---:|---:|---:|
| 108 | 12 | 48 | 100% | 0.060 s | 0.068 s |
| 972 | 12 | 480 | 100% | 1.186 s | 1.235 s |
| 10,092 | 12 | 5,040 | 100% | 40.659 s | 41.221 s |

Ölçülen ampirik üs:

- Üç noktanın log-log uyumu: yaklaşık `N^1.44`.
- 972 ile 10,092 arasındaki büyük-model yerel uyumu: yaklaşık `N^1.51`.
- Bu model ailesi için pratik tahmin: `O(N^1.5)`; heap maliyeti açıkça
  yazılırsa yaklaşık `O(N^1.5 log N)`.

Yaklaşık çekirdek süre modeli, `N >= 1,000` için:

```text
t(N) ~= 4.0e-5 * N^1.5 saniye
```

Bu modelin ölçüm dışı ekstrapolasyonları:

| Üçgen | Tahmini süre | Makul belirsizlik |
|---:|---:|---:|
| 100,000 | yaklaşık 21 dakika | 17–25 dakika |
| 200,000 | yaklaşık 60 dakika | 47–70 dakika |
| 1,000,000 | yaklaşık 11 saat 7 dakika | 8–13 saat |

Bu tahminler yalnız aynı düzenli grid-küp ailesi için kullanılmalıdır.

### 3.3 Hacim sınırı ablation sonucu

Hacim yüzdesini değiştirmek hızlandırma sağlamadı:

| Başlangıç | Taban | Sonuç | Korunan hacim | Core medyan |
|---:|---:|---:|---:|---:|
| 108 | 99% | 12 | 100% | 0.0602 s |
| 108 | 90% | 12 | 100% | 0.0606 s |
| 108 | 50% | 8 | 50% | 0.0597 s |
| 972 | 99% | 12 | 100% | 1.173 s |
| 972 | 90% | 12 | 100% | 1.180 s |
| 972 | 50% | 8 | 50% | 1.173 s |

12 üçgene kadarki düzlemsel collapse'lar hacmi değiştirmez. Bu yüzden 99%,
90% ve 50% pahalı yoğun-grid fazının tamamını çalıştırır. 50% yalnız iki ek
collapse kabul ederek küpü 8 üçgene ve 50% hacme indirir. Hacim tabanını
değiştirmek performans çözümü değildir.

## 4. Ölçülmüş kök neden

### 4.1 İç sayaçlar

Ad hoc instrumentasyonla ölçülen değerler:

| Üçgen | Collapse | Max source derece | Max target derece | Ortalama refresh vertex | Ortalama derece taraması | Heap push/pop |
|---:|---:|---:|---:|---:|---:|---:|
| 108 | 48 | 6 | 13 | 10.1 | 52.1 | 3,750 |
| 972 | 480 | 6 | 31 | 21.6 | 133.4 | 92,958 |
| 10,092 | 5,040 | 6 | 91 | 61.4 | 415.1 | 3,012,158 |

Toplam refresh derece taraması `2,501 -> 64,055 -> 2,092,355` büyüdü. 972 ile
10,092 arasındaki artış yaklaşık `N^1.49` davranışıdır.

972 üçgenlik modelde son kabul edilen collapse sonrasındaki lazy-heap boşaltma:

- Toplam pop: `92,958`.
- Son collapse sonrasındaki stale pop: `29,679`.
- Toplam süre: `1.198 s`.
- Son boşaltma: `0.029 s`, yaklaşık 2.4%.

Son heap drain görünür olsa da ana darboğaz değildir. Ana maliyet, süreç boyunca
büyüyen one-ring'lerin tekrar tekrar taranması ve milyonlarca heap kaydı
üretilip işlenmesidir.

### 4.2 Neden yüksek valans oluşuyor?

1. Düzlemsel gridde çok sayıda yönlü edge adayı aynı QEM maliyetine, genellikle
   tam `0` değerine sahiptir.
2. Mevcut heap kaydı `(cost, source, target, version)` biçimindedir. Maliyetler
   eşit olduğunda sıra vertex kimliklerinden gelir.
3. Endpoint-preserving collapse yeni ve dengeli bir vertex üretmez; kaynak
   mevcut hedef endpoint'e taşınır.
4. Deterministik fakat valans-bilinçsiz sıra, birçok collapse'ı aynı hedeflerde
   biriktirerek fan/hub vertexler oluşturur.
5. Kaynak derece en fazla 6 kalırken hedef derece `13 -> 31 -> 91` büyür.
   Grid kenarı `m ~= sqrt(N/12)` olduğundan hedef derece `O(sqrt N)` olur.
6. Her collapse sonrası `collapse_affected_vertices()`, `incident_edges()` ve
   `refresh_one_ring()` büyüyen hedef one-ring'ini tarar ve yeni yönlü heap
   kayıtları ekler.

Sonuç:

```text
collapse sayısı             O(N)
collapse başına frontier    O(sqrt N)
üretilen heap kaydı         O(N^1.5)
heap push/pop maliyeti      O(log N)
toplam                      O(N^1.5 log N), ölçümde yaklaşık O(N^1.5)
```

### 4.3 İlgili kod yolları

- `core/simplify.py`
  - `HeapRecord`
  - `DirectionalCandidateHeap._refresh_direction()`
  - `DirectionalCandidateHeap.refresh_one_ring()`
  - `DirectionalCandidateHeap.pop_valid()`
  - `collapse_affected_vertices()`
  - `incident_edges()`
  - ana `simplify()` döngüsü
- `core/quadric.py`
  - `directional_endpoint_cost()`
- `core/topology.py`
  - `CollapseDelta`
  - `Topology.simulate()` ve `Topology.apply()`
- `core/volume.py`
  - `evaluate_minimum_retained_volume()`

## 5. Uygulama sırası

Her dilim ayrı ölçülmeli ve mümkünse bağımsız bisect edilebilir commit olmalıdır.
Bir sonraki dilime, önceki dilimin correctness ve performans kabulü geçmeden
başlanmamalıdır.

### Dilim P0 — Tekrarlanabilir benchmark ve profiler harness'ı

**Öncelik: zorunlu, ilk iş.** Mevcut performans sayaçları ad hoc Blender
ifadeleriyle alındı; kalıcı harness henüz yoktur.

Önerilen dosya:

```text
metrics/run_volume_performance.py
```

Harness şunları üretmelidir:

- Ortam: Blender, Python, NumPy, OS, CPU, commit ve dirty status.
- Dosya hash'i, vertex/triangle sayısı ve hacim ayarı.
- En az bir warm-up ve üç ölçüm; medyan/min/max.
- OBJ import, preflight/snapshot, `simplify()`, commit ve toplam süre.
- Kabul edilen collapse ve ret nedeni sayıları.
- Heap push, pop, stale pop, rebuild ve maksimum heap boyutu.
- Max/ortalama source-target valansı.
- Refresh call, affected vertex ve derece tarama toplamları.
- Son üçgen, retained volume, stop reason ve çıktı fingerprint'i.
- JSON ve kısa Markdown tablo çıktısı; örneğin
  `results/performance/<timestamp>/`.

Beklenen komut arayüzü:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\metrics\run_volume_performance.py -- `
  --repeats 3 --volume-floor 0.90 `
  --inputs .\closed_cube_108_triangles.obj `
           .\closed_cube_972_triangles.obj `
           .\closed_cube_10092_triangles.obj
```

Bu komut henüz mevcut değildir; P0'ın teslimat sözleşmesidir.

### Dilim P1 — QEM eşitliğinde valans-dengeli edge seçimi

**Öncelik: en yüksek; ölçülmüş kök nedene doğrudan müdahale.**

QEM maliyeti her zaman birinci anahtar kalmalıdır. Yalnız eşit maliyetli adaylar
arasında, collapse sonrası birleşik vertex derecesi en dengeli olan edge önce
seçilmelidir.

Güvenli tahmin:

```text
merged_neighbors = (neighbors(source) union neighbors(target))
                   - {source, target}
predicted_degree = len(merged_neighbors)
```

Kapalı manifold iç edge için kısa formül genellikle:

```text
predicted_degree = degree(source) + degree(target) - 4
```

İlk tie-break önerisi:

```text
valence_excess = max(0, predicted_degree - 6)
record = (qem_cost, valence_excess, predicted_degree,
          source, target, version)
```

Notlar:

- Aynı edge'in yönünü değiştirmek birleşik topolojik valansı değiştirmez.
  Kazanç, eşit maliyetli **farklı edge'ler** arasındaki seçimden gelir.
- İki yön yine ayrı tutulmalıdır; endpoint konumu, QEM maliyeti ve geometrik
  kapılar yöne bağlıdır.
- İlk deney yalnız tam eşit QEM maliyetinde lexicographic tie-break kullanmalı.
  QEM'e ağırlıklı valans cezası eklemek veya yakın maliyetleri bucket'lamak,
  ayrı ve kontrollü bir deney olmadan yapılmamalıdır.
- Topoloji değişince predicted degree yeniden hesaplanmalı ve mevcut version
  invalidation sözleşmesine dahil edilmelidir.

P1 kabul ölçütleri:

- Üç küp yine `12` üçgen ve `100%` hacim üretir.
- Çıktı her tekrarda byte-deterministic olur.
- `max_target_degree` ve `heap_push/pop` tabandan belirgin biçimde düşer.
- 10,092 üçgende medyan core süre en az 15% iyileşir.
- 108 ve 972 üçgende 10% üzerinde regresyon olmaz.
- Ampirik ölçek üssü düşme yönünde olmalıdır; hedef `<= 1.25`.

### Dilim P2 — Kesin minimal refresh frontier

**Öncelik: yüksek; P1 sonrasında profil ile doğrula.**

Mevcut akış source, target, iki one-ring ve bu vertexlerin incident edge'lerini
yeniden tarar. `CollapseDelta` daha kesin değişim bilgisi taşıyacak biçimde
genişletilebilir:

```text
removed_edges
added_edges
adjacency_changed_vertices
quadric_changed_vertices
```

Yalnız şu adaylar invalid/reinsert edilmelidir:

- Kaldırılan veya eklenen edge yönleri.
- Endpoint quadric'i değişen vertexlere incident edge'ler.
- Link-condition sonucu değişebilecek, adjacency'si değişen vertexlere incident
  edge'ler.

Risk: Frontier fazla daraltılırsa geçerli bir aday eski maliyet/version ile
kalabilir veya daha önce reddedilmiş bir aday yeniden denenmeyebilir. Bu dilim
yalnız mevcut testlerle değil, full-rebuild oracle ile doğrulanmalıdır:

1. Küçük rastgele kapalı manifold mesh üret.
2. Her kabul edilen collapse sonrası incremental queue snapshot al.
3. Aynı topolojiden queue'yu sıfırdan kur.
4. Aktif yön seti, güncel cost ve bir sonraki seçim eşdeğerliğini karşılaştır.
   Full rebuild ile incremental queue'nun sayısal version değerlerinin aynı
   olması gerekmez; hiçbir stale kaydın güncel aday olarak seçilmemesi gerekir.

Mevcut `rejected_candidate_reinserted_after_refresh` testi korunmalıdır.

### Dilim P3 — Lazy heap büyümesini sınırlama

**Öncelik: orta; P1/P2 sonrasında yeniden ölç.**

İki deney seçeneği vardır:

1. **Periyodik heap rebuild/compaction**
   - `len(heap) / live_direction_count` veya stale-pop oranı belirli eşiği
     aşınca queue'yu canlı topolojiden yeniden kur.
   - Rebuild, aynı version'da reddedilmiş adayları körlemesine yeniden ekleyip
     sonsuz ret döngüsü oluşturmamalıdır. Reddedilen `(direction, version)`
     durumu korunmalıdır.
2. **Indexed/mutable priority queue**
   - Her yön için yalnız tek aktif kayıt tut.
   - Eski kayıt birikimini kaldırır fakat uygulama karmaşıklığı daha yüksektir.

972 üçgende son stale drain yalnız 2.4% olduğu için sadece final drain'i
hızlandırmak yeterli değildir. Kabul, toplam push/pop ve maksimum heap belleği
üzerinden verilmelidir.

### Dilim P4 — Yönlü aday çoğaltmasını azaltma deneyi

**Öncelik: orta-düşük; correctness riski var.**

Her geometrik edge bugün iki yönle heap'e eklenir. Olası deney:

- Edge seviyesinde iki yönün QEM maliyetini birlikte tut.
- Önce daha ucuz yönü queue'ya koy.
- İlk yön reddedilirse aynı edge'in ikinci yönünü dene.

Bu yaklaşık iki kat kayıt azaltabilir; ancak iki yönün topoloji sonrası
geometrisi ve kapı sonucu farklıdır. İkinci yön hiçbir durumda kaybolmamalı,
deterministik sıra ve rejected-version sözleşmesi korunmalıdır. P1/P2/P3
sonuçları yeterliyse bu dilim uygulanmamalıdır.

### Dilim P5 — Düzlemsel bölgeleri toplu sadeleştirme

**Öncelik: potansiyel kazanç en yüksek, uygulama riski yüksek.**

Yoğun grid-küp gibi girişlerde binlerce ayrı collapse yerine:

1. Normal ve düzlem ofseti toleransı içinde bağlı coplanar triangle patch'leri
   bul.
2. Patch boundary loop'larını çıkar.
3. Crease ve farklı düzlemlerle paylaşılan boundary vertexlerini koru.
4. İç grid vertexlerini toplu kaldır.
5. Basit boundary polygonunu yeniden üçgenle.
6. Bütün patch'leri birleştirip kapalı manifold, winding ve hacmi doğrula.

Küp için beklenen yol altı quad patch'i doğrudan 12 üçgene indirmektir. Patch
tespiti ve yeniden üçgenleme `O(N)` olabilir; collapse heap'i tamamen atlanır.

İlk kapsam yalnız şu şartlarla sınırlandırılmalıdır:

- `VOLUME_LIMIT` modu.
- Tam coplanar veya belgelenmiş çok sıkı tolerans.
- Tek basit boundary loop; delik yok.
- Patch üzerinde korunacak UV/material/custom attribute yok; mevcut preflight
  sözleşmesi geçerli.
- Patch boundary'si ve sharp/crease geometrisi değişmez.

Near-coplanar yüzler, delikli patch'ler ve sanatsal retopoloji bu ilk dilime
dahil edilmemelidir. Bu yol sonuç topolojisini değiştireceği için mevcut
collapse yolu fallback olarak korunmalıdır.

### Dilim P6 — Topoloji kapısı ve adjacency veri yapısı optimizasyonu

**Öncelik: profil sonrası.** Olası alt deneyler:

- `link_condition_reason()` için komşu-set intersection sayısını ve maliyetini
  ölç; gerekirse yerel ortak-komşu sayacı/cache kullan.
- Python `dict[int, set[int]]` hot path'lerini daha kompakt adjacency
  temsilleriyle karşılaştır.
- Duplicate-face ve edge-incidence indekslerinin yalnız gerçek değişimlerde
  güncellendiğini doğrula.
- Küçük set allocation'larını tekrar kullan veya geçici birleşimleri azalt.
- `CollapseDelta` üretimindeki kopyaları profil sonucu kadar azalt.

Cache anahtarı mutlaka yerel version içermeli; topoloji değişiminden sonra eski
ret veya cost sonucu kullanılamaz.

### Dilim P7 — Native çekirdek / vectorization

**Öncelik: yalnız P1–P6 sonrası profil hâlâ yetersizse.**

- QEM başlangıç hesabı zaten NumPy kullanır; önce gerçek hot path'i doğrula.
- Python set/dict ve heap döngüsü baskın kalırsa C++/Rust/Cython native çekirdek
  veya uygun bir mesh simplification kütüphanesi değerlendirilebilir.
- Blender ile paketleme, ABI, Windows dağıtımı ve lisans maliyeti ayrıca kabul
  edilmelidir.
- CGAL veya meshoptimizer doğrudan drop-in değildir; endpoint, hacim, rapor ve
  transaction sözleşmelerinin nasıl korunacağı prototiple gösterilmelidir.

### Dilim P8 — Kontrollü paralellik

**Öncelik: düşük.** Ana collapse döngüsü ardışık bağımlıdır; komşu collapse'lar
aynı topolojiyi değiştirir. Global olarak birden fazla collapse'ı paralel
çalıştırmak ilk çözüm değildir.

Yalnız güvenli adaylar:

- Bağımsız coplanar patch tespiti/analizi.
- Başlangıç face quadric veya salt-okunur metrik hesapları.
- Birbirinden topolojik olarak ayrık bileşenler; ancak mevcut ürün kapalı tek
  mesh sözleşmesi ve çıktı sırası korunmalıdır.

Thread/worker overhead'i küçük meshleri yavaşlatmamalıdır.

### Dilim P9 — İlerleme, iptal ve büyük iş kullanıcı deneyimi

Bu ham çalışma süresini azaltmaz fakat dakikalar/saatler sürebilecek koşular
için gereklidir:

- Ana döngüde güvenli aralıklarla cooperative cancellation kontrolü.
- Kabul edilen/istenen collapse, elapsed time ve yaklaşık kalan iş raporu.
- Blender UI'yi kilitlemeyen modal/chunked yürütme araştırması.
- İptalde transaction sözleşmesi gereği Blender mesh'ine kısmi commit yok.

Performans kazanımı olarak raporlanmamalıdır; ayrı UX dilimidir.

## 6. Uygulanmaması veya tek başına yeterli sayılmaması gereken fikirler

- **Hacim tabanını 99%, 90% veya 50% yapmak:** Yoğun düzlemsel fazı azaltmaz;
  ölçümle zaman farkı olmadığı doğrulandı.
- **Yalnız Target Ratio'yu 12 üçgene ayarlamak:** Son stale drain'i azaltabilir,
  fakat pahalı `N/2` collapse ve büyüyen refresh frontier aynı kalır.
- **Yalnız final heap drain'i hızlandırmak:** 972 testinde toplamın yaklaşık
  2.4%'üdür.
- **QEM maliyetini valans cezasıyla keyfi değiştirmek:** Geometrik önceliği ve
  ürün sonucunu değiştirebilir. İlk çözüm yalnız eşit-cost tie-break olmalıdır.
- **Geometrik/topolojik kontrolleri daha da kapatmak:** Volume mode zaten
  geometri kalite kapılarını atlar; manifold/dejenere kontrolleri kaldırmak
  geçersiz mesh üretir.
- **Kör global paralellik:** Collapse'lar bağımlıdır ve race/stale topology
  üretir.
- **Ölçmeden native rewrite:** Önce P1–P6 ve profiler sonucu tamamlanmalıdır.

## 7. Her dilim için kabul kapıları

### 7.1 Correctness

- `closed_cube_108`, `972`, `10092`: 12 üçgen, retained volume 1.0,
  `volume_limit_reached`.
- Sonuç `topology_preflight()` kontrolünü geçer.
- Aynı giriş/ayar iki koşuda byte-identical verts/tris ve aynı raporu üretir.
- `TARGET_RATIO` modu ve strict quality-stop davranışı değişmez.
- Hatalı/preflight-rejected/cancelled koşuda mesh fingerprint değişmez.
- Shared data split ve tek commit/Undo sözleşmesi korunur.

### 7.2 Performans

- Aynı makinede aynı harness ve üç tekrar medyanı kullan.
- Tek değişiklik için 10,092 core sürede en az 15% kazanç ara.
- 108/972 üzerinde 10% üzeri regresyon kabul etme.
- Süre kadar `max_target_degree`, `refresh_degree_scan_sum`, heap push/pop ve
  peak heap ölç.
- Bir optimizasyon süreyi düşürüp heap belleğini ciddi artırıyorsa bunu ayrı
  trade-off olarak raporla; otomatik kabul etme.
- 100k tam koşuyu ancak 10,092 kapısı geçtikten sonra çalıştır.

### 7.3 Test komutları

Blender'sız çekirdek testleri:

```powershell
python .\tests\test_core_volume.py
python .\tests\test_core_simplify.py
python .\tests\test_core_gates.py
python .\tests\test_core_topology.py
python .\tests\test_core_qem.py
```

Blender testleri:

```powershell
$blender = 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe'

& $blender --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_blender_geometry.py
& $blender --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_blender_simplify.py
& $blender --background --factory-startup --python-exit-code 1 `
  --python .\tests\run_blender_tests.py
& $blender --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_addon_operator.py
```

Paketleme ve temiz kurulum testi:

```powershell
.\tools\build_addon.ps1

& $blender --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_addon_install.py -- `
  --zip .\dist\low-poly-mesh-optimizer-0.2.0.zip
```

Foreground Undo kabulü `docs/MANUAL-ACCEPTANCE.md` belgesine göre ayrıca
yapılmalıdır.

## 8. Önerilen ilk devam oturumu

1. `git status --short` ve ilgili diff'i incele; çalışma ağacını temizleme.
2. Bu belge ve kök `HANDOFF.md` içindeki mevcut sözleşmeleri yeniden doğrula.
3. P0 benchmark harness'ını uygula; mevcut tabloları tekrar üretmeden P1'e
   başlama.
4. P0 sonuç artefaktını kaydet ve baseline hash'lerini raporla.
5. Yalnız P1 valans tie-break deneyini uygula.
6. Full çekirdek/Blender testlerini ve P0 benchmark'ı çalıştır.
7. Sonuçları bu belgeye ekle: süre, ölçek üssü, valans, heap ve çıktı hash'i.
8. P1 RED/INCONCLUSIVE ise geri dönülebilir bağımsız commit/diff olarak bırak;
   P2 ile aynı değişiklikte karıştırma.

İlk hipotez:

> Tam eşit QEM maliyetlerinde düşük predicted merged valence tercih edilirse,
> düzlemsel gridlerde target valansı `O(sqrt N)` büyümek yerine sınırlı kalır;
> refresh/heap kayıtları yaklaşık lineerleşir ve toplam süre `O(N log N)`
> seviyesine yaklaşır.

Bu hipotez ölçülmeden başarılı kabul edilmemelidir.
