# Mimari — Blender Low-Poly Mesh Optimizasyon Eklentisi

> Statü: **v0.1 için kabul edilmiş tasarım sözleşmesi; Faz 0A probe'u uygulanmış**
>
> Ürün eklentisi henüz yoktur. Faz 0A doğrulama kodu `spike/` altındadır. Bu
> belge ürün kodunun davranışını tanımlar; performans sonucu iddia etmez.

Gezinme: [`HANDOFF.md`](../HANDOFF.md) ·
[`Faz 0 planı`](PHASE0-VALIDATION-PLAN.md) ·
[`Faz 1 planı`](PHASE1-IMPLEMENTATION-PLAN.md)

## 1. Tasarım amacı

Sistem, üçgenlenmiş bir mesh üzerinde endpoint koruyan yönlü half-edge collapse
işlemleri uygular. Aday sırası QEM maliyetinden gelir; kabul kararı topoloji,
geometri ve kullanıcı bütçelerini ayrı kapılarda değerlendirir.

İki ilke mimariyi sınırlar:

1. Blender entegrasyonu ile sadeleştirme çekirdeği birbirinden ayrılır.
2. Aktif Blender mesh'i, bütün hesap başarıyla tamamlanmadan değiştirilmez.

## 2. Bileşen sınırları

```text
addon/
  __init__.py       extension kaydı
  ui.py             panel ve ayarlar
  operator.py       preflight, transaction, raporlama
  bridge.py         Blender mesh <-> çalışma dizileri
  bvh_ref.py        değişmeyen orijinal yüzey BVH adaptörü

core/
  topology.py       komşuluk, link condition, collapse simülasyonu/uygulaması
  quadric.py        yönlü endpoint QEM maliyetleri
  gates.py          kabul kapıları ve ret nedenleri
  volume.py         signed volume ve bütçe takibi
  simplify.py       öncelik kuyruğu ve ana döngü
  contracts.py      seçenek ve rapor veri yapıları
  reference.py      referans yüzey protokolü

tests/              Blender'sız çekirdek testleri
metrics/            Blender baseline ve ölçüm harness'ı
results/            makine tarafından üretilen sonuçlar
```

**Kabul edilmiş karar:** `core/` içinde `bpy` veya `mathutils` import edilmez.
Blender'ın BVH ve polygon tessellation servisleri `addon/` tarafından adaptör
arayüzleri üzerinden sağlanır.

Önerilen referans yüzey sözleşmesi:

```python
class ReferenceSurface:
    def nearest(self, points):
        """(N, 3) noktalar -> mesafe (N,), geometrik normal (N, 3)."""
        raise NotImplementedError
```

## 3. Girdi preflight sözleşmesi

Operatör, çalışma dizilerini oluşturmadan önce aşağıdaki koşulları kontrol eder:

| Kontrol | Kabul şartı | Başarısızlık davranışı |
|---|---|---|
| Mod | Object Mode | Mesh değişmeden hata |
| Seçim | Tek aktif `MESH` obje | Mesh değişmeden hata |
| Scale | `(1, 1, 1)` | “Scale uygula” yönlendirmesi |
| Modifier | Stack boş | “Modifier'ları uygula/kaldır” yönlendirmesi |
| Yüzler | Tamamı üçgen | “Triangulate et” yönlendirmesi |
| Topoloji | Tutarlı yönlendirilmiş, kapalı/watertight 2-manifold | Mesh değişmeden hata |
| Materyal | En fazla bir materyal | v0.1 kapsam hatası |
| UV | UV layer yok | v0.1 kapsam hatası |
| Shape key | Yok | v0.1 kapsam hatası |
| Vertex group | Yok | v0.1 kapsam hatası |
| Özel veri | Korunması gereken loop/vertex attribute yok | v0.1 kapsam hatası |
| Boundary | Boundary edge yok | `open_mesh_unsupported` hatası |

Obje konumu ve rotasyonu uygulanmış olmak zorunda değildir. Bütün geometrik
hesaplar object-local koordinatlarda yapılır; scale uygulanmış olduğu için
mesafe ve hacim oranları görünen şekille tutarlıdır.

Non-manifold veya açık geometri v0.1'de bölgesel olarak iyileştirilmeye,
kapatılmaya ya da kilitlenmeye çalışılmaz. Preflight tüm işlemi reddeder. Kapalı
manifold bir mesh'teki belirli bir collapse'ın manifoldluğu bozması ise
link-condition kapısında aday bazında reddedilir.

## 4. Transaction ve veri akışı

```text
aktif Blender mesh
        |
        | preflight
        v
orijinal immutable snapshot ------> BVH referansı
        |
        +------> verts/tris/topoloji çalışma kopyası
                         |
                         v
                    simplify()
                         |
             başarı -----+----- hata/iptal
                |                   |
                v                   v
        tek seferlik commit     hiçbir commit yok
```

1. Orijinal vertex ve triangle dizileri değişmeyen snapshot olarak tutulur.
2. BVH bu snapshot üzerinden bir kez oluşturulur.
3. Bütün collapse işlemleri çalışma dizilerinde yürütülür.
4. Başarı sonunda sonuç compact edilir ve aktif mesh'e tek seferde yazılır.
5. `obj.data.users > 1` ise commit öncesinde aktif obje için mesh data kopyalanır.
6. Operatör Blender'ın tek Undo adımı olarak kaydedilir.
7. Exception veya kullanıcı iptalinde Blender data-block'una kısmi sonuç yazılmaz.

**Bilinen ayrım:** Bu tek-sonuç yolundaki `compact()` çıktısı, ortak vertex
buffer kullanan LOD zinciriyle aynı veri ürünü değildir. Faz 3 ortak-buffer yolu
orijinal vertex indekslerini koruyan ayrı bir export temsili kullanmalıdır.

## 5. Topoloji temsili

Başlangıç veri yapıları:

```python
verts      : float64[N, 3]
tris       : int32[M, 3]
quadrics   : float64[N, 10]
v_alive    : bool[N]
t_alive    : bool[M]
v_tris     : dict[int, set[int]]
v_neighbors: dict[int, set[int]]
edge_ver   : dict[tuple[int, int], int]
heap       : list[tuple[float, int, int, int]]
```

Heap kaydı `(cost, source, target, version)` biçimindedir. Aynı geometrik edge'in
iki yönü farklı adaydır; `source -> target` ve `target -> source` endpoint QEM
maliyetleri ayrı hesaplanır.

Bir collapse sonrasında yalnız etkilenen one-ring içindeki komşuluk, quadrics ve
yönlü heap kayıtları yenilenir. Eski heap kayıtları silinmez; sürüm numarası
eşleşmeyen kayıtlar çekildiklerinde atılır.

## 6. Half-edge collapse ve QEM

`source -> target` işlemi:

- `source` vertex'ini kaldırır.
- `source-target` edge'ine komşu iki üçgeni kaldırır.
- `source` kullanan kalan üçgenleri `target` kullanacak biçimde yeniden bağlar.
- Yeni vertex konumu üretmez.

Birleşik quadric:

```text
Q = Q_source + Q_target
cost(source -> target) = p_target^T Q p_target
```

Collapse kabul edildiğinde `Q_target = Q_source + Q_target` olur.

**Kabul edilmiş karar:** `(source, target)` çifti yalnız ileri collapse kaydıdır.
Tam incremental Undo veya progressive vertex-split kaydı değildir. Tam geri alma
için kaldırılan yüzler, yeniden bağlanan indeksler ve taşınan öznitelikler gibi
ek bilgi gerekir.

## 7. Topolojik kabul kapısı

Geometrik kontrollerden önce adayın topolojik olarak collapse edilebilir olması
gerekir.

İç edge için link condition özeti:

```text
link(source) ∩ link(target) == link(source-target)
```

Manifold iç edge'de sağ taraf, edge'e komşu iki üçgenin karşı vertex'lerinden
oluşur. Eşitlik sağlanmıyorsa collapse duplicate face, non-manifold vertex fanı
veya topolojik kayıp oluşturabilir; aday reddedilir.

Ek topoloji kuralları:

- Edge tam iki canlı üçgene komşu değilse aday reddedilir.
- Simülasyon duplicate vertex indeksli veya sıfır alanlı üçgen üretiyorsa aday
  reddedilir.
- Aynı vertex üçlüsünden duplicate face oluşuyorsa aday reddedilir.
- Etkilenen yüzlerin winding tutarlılığı korunmalıdır.

CGAL de half-edge collapse sonrasında 2-manifoldluğu korumak için link condition
kontrolünü temel topolojik şart olarak kullanır:
[CGAL Surface Mesh Simplification](https://doc.cgal.org/latest/Surface_mesh_simplification/index.html).

## 8. Kapalı mesh hacmi

### 8.1 Başlangıç hacmi

Tutarlı yönlendirilmiş üçgen yüzey için:

```text
V = (1/6) * sum(a dot (b cross c))
```

`initial_closed_volume`, kapalı başlangıç mesh'inin signed volume toplamıdır.
Payda:

```text
volume_denominator = abs(initial_closed_volume)
volume_epsilon = 1e-12 * bbox_diagonal^3
```

`volume_denominator <= volume_epsilon` ise yüzde tabanlı hacim bütçesi sayısal
olarak anlamlı kabul edilmez ve işlem başlamaz.

**Kabul edilmiş kapsam:** Açık veya delikli mesh için sanal kapatma yapılmaz.
Boundary edge preflight sırasında bulunursa hacim hesabına geçilmeden işlem
reddedilir.

Bu sınır yalnız teknik bir varsayım değildir; v0.1 maliyet kararıdır. Açık mesh
için cap üretimi, boundary semantiği veya alternatif normalize metrik çekirdeğe
hazırlık amacıyla eklenmez.

### 8.2 Triangle Target yerel ve toplam hacim bütçesi

Aday patch için aynı yerel orijin kullanılarak:

```text
delta_volume = signed_volume(new_patch) - signed_volume(old_patch)
local_drift  = abs(delta_volume) / volume_denominator
candidate_volume = current_closed_volume + delta_volume
total_drift = abs(candidate_volume - initial_closed_volume)
              / volume_denominator
```

Kabul şartları:

```text
local_drift <= max_local_volume_drift
total_drift <= max_total_volume_drift
```

İki metrik de mutlak değerdir; hacim küçülmesi ve büyümesi aynı biçimde
sınırlandırılır. Collapse kabul edilirse `current_closed_volume` candidate
değerine güncellenir.

Patch hesabında bütün koordinatlardan ortak bir yerel orijin çıkarılır. Eski ve
yeni yerel patch aynı dış sınırı paylaştığı için fark ötelemeden bağımsızdır;
yerel koordinatlar float64 hassasiyet kaybını azaltır.

### 8.3 İki aşamalı Volume Limit modu

`VOLUME_LIMIT` modu üçgen hedefini döngü sonlandırma koşulu olarak kullanmaz.
İlk aşama daha önce collapse edilmemiş ve daha önce collapse edilmiş patch'lere
edge-komşu olmayan adayları tüketir. Aday bölge,
`CollapseDelta.removed_faces + rewired_faces` kararlı face-slot kümesidir.

```text
priority_local_drift = abs(delta_volume) / abs(initial_closed_volume)
priority_local_drift <= max_local_volume_drift
```

Bu koşulu geçen collapse genel hacim farkına bakılmadan kabul edilir. Patch'in
face kimlikleri `priority_locked_faces` kümesine eklenir ve sonraki hiçbir aday
bu patch'e yeniden dokunamaz. İlk aşamada uygun aday kaldığı sürece ikinci aşama
başlamaz.

İlk aşama tükendiğinde bütün canlı yönlerden yeni aday kuyruğu kurulur. Kilitli
patch'e dokunmayan kalan adaylar için:

```text
candidate_volume = current_closed_volume + delta_volume
candidate_total_drift = abs(candidate_volume - initial_closed_volume)
                        / abs(initial_closed_volume)
candidate_total_drift <= max_total_volume_drift
```

şartı aranır. Genel fark simetriktir; hacim artışı ve azalması aynı biçimde
sınırlandırılır. Genel fark nedeniyle ertelenen adaylar, başka bir kabul current
volume değerini değiştirdiyse yeniden değerlendirilir.

`minimum_retained_volume_ratio` ve `limit_volume_change_per_collapse` yalnız
eski sahne/API uyumluluğu için veri sözleşmesinde tutulur; Volume Limit kararına
katılmaz ve panelde gösterilmez. `preserve_surface_shape` bağımsız opt-in kapı
olarak normal flip, minimum üçgen açısı, örneklemeli yüzey mesafesi ve normal
sapmasını etkinleştirir. Yalnız bu durumda orijinal mesh BVH referansı kurulur.

Nihai stop reason genel farkta `total_volume_limit_reached`, kilitli patch'ler
baskınsa `region_lock_exhausted`, şekil kapıları baskınsa
`shape_budget_exhausted` olur.

## 9. Geometrik kabul kapıları

Topoloji kapısından sonra kontroller ucuzdan pahalıya şu sırada uygulanır:

1. **Normal flip:** Eşlenebilen eski/yeni yüzlerde dot product yön değişimini
   reddeder.
2. **Üçgen kalitesi:** Dondurulan iç değer `min_triangle_angle_deg = 5` olur.
3. **Yerel hacim sapması.**
4. **Toplam hacim bütçesi.**
5. **Örneklemeli yüzey mesafesi ve normal sapması.**

Referans BVH başlangıç mesh'inden bir kez oluşturulur. Mesafe sınırı:

```text
max_surface_distance = max_surface_distance_ratio * bbox_diagonal
```

Normal açısı, yeni geometrik triangle normali ile en yakın orijinal triangle'ın
geometrik normali arasında ölçülür. Smooth shading veya custom split normal bu
metriğin parçası değildir.

**Faz 0 kararı:** Adversarial probe'da sıfır bilinen ihlal kaçıran düzen,
`ceil(longest_edge / distance_threshold)` bölümlü adaptif barycentric grid oldu.
Bu düzen v0.1 başlangıç seçimi olarak donduruldu. “3 köşe + merkez yeterlidir”
kabulü kullanılmaz.

**Bilinen sınırlamalar:**

- Yeni yüzeyden orijinale örneklemeli sorgu, sürekli Hausdorff mesafesi değildir.
- Runtime kapısı orijinalden yeniye bütün yüzey kapsamını kanıtlamaz.
- Normal flip ve yakınlık kontrolleri global self-intersection yokluğu sağlamaz.
- CGAL belgeleri de standart simplification'ın ek kontrol olmadan
  self-intersection üretebileceğini belirtir. v0.1 bu özelliği garanti etmez.

## 10. Ana döngü sözleşmesi

```python
def simplify(verts, tris, locked, reference, volume_state, options):
    topo = build_topology(verts, tris)
    quadrics = compute_initial_quadrics(verts, tris)
    heap, edge_ver = build_directional_heap(topo, quadrics, locked)
    report = SimplifyReport.initial(len(tris))

    target_triangles = int(len(tris) * options.target_ratio)

    while topo.alive_triangle_count > target_triangles and heap:
        cost, source, target, version = heappop(heap)

        if version != edge_ver.get((source, target)):
            continue

        reason = topology_rejection_reason(topo, source, target, locked)
        if reason is not None:
            report.reject(reason)
            continue

        old_patch, new_patch = simulate_collapse(topo, source, target)

        reason = geometry_rejection_reason(
            old_patch=old_patch,
            new_patch=new_patch,
            reference=reference,
            volume_state=volume_state,
            options=options,
        )
        if reason is not None:
            report.reject(reason)
            continue

        delta_volume = volume_delta(old_patch, new_patch)
        apply_collapse(topo, source, target)
        volume_state.accept(delta_volume)
        quadrics[target] += quadrics[source]
        refresh_one_ring_candidates(heap, edge_ver, topo, quadrics, target)
        report.accept()

    report.finish(
        final_triangles=topo.alive_triangle_count,
        final_volume_drift=volume_state.total_drift,
        stop_reason=(
            "target_reached"
            if topo.alive_triangle_count <= target_triangles
            else "quality_budget_exhausted"
        ),
    )
    return compact(verts, tris, topo), report
```

Bir aday reddedildikten sonra çevresinde başka collapse gerçekleşirse yönlü
maliyeti ve kapı sonucu değişebilir. One-ring yenilemesi, daha önce reddedilmiş
kenarları da yeni sürümle tekrar kuyruğa ekler.

## 11. Seçenek ve rapor sözleşmeleri

```python
@dataclass(frozen=True)
class SimplifyOptions:
    optimization_mode: Literal["TARGET_RATIO", "VOLUME_LIMIT"]
    target_ratio: float                 # 0 < value <= 1
    minimum_retained_volume_ratio: float # deprecated compatibility field
    limit_volume_change_per_collapse: bool = False # deprecated compatibility field
    preserve_surface_shape: bool = False
    max_local_volume_drift: float       # 0 <= value <= 1
    max_total_volume_drift: float       # 0 <= value <= 1
    max_surface_distance_ratio: float   # 0 <= value <= 1, bbox diagonal oranı
    max_normal_deviation_deg: float     # 0 <= value <= 180
    min_triangle_angle_deg: float = 5.0

@dataclass
class SimplifyReport:
    initial_triangles: int
    final_triangles: int
    requested_ratio: float
    achieved_ratio: float
    accepted_collapses: int
    accepted_priority_collapses: int
    accepted_total_collapses: int
    adjacency_deferred_candidates: int
    local_limit_deferred_candidates: int
    region_lock_rejections: int
    independent_region_pass_complete: bool
    priority_exceeded_total_limit: bool
    rejected_by_reason: dict[str, int]
    max_sampled_surface_distance_ratio: float | None
    max_sampled_normal_deviation_deg: float | None
    final_volume_drift: float
    final_retained_volume_ratio: float
    stop_reason: Literal[
        "target_reached", "total_volume_limit_reached", "region_lock_exhausted",
        "shape_budget_exhausted", "quality_budget_exhausted"
    ]
    warnings: list[str]
```

Ret nedenleri en az şunları ayırır:

```text
topology_link_condition
duplicate_or_degenerate
normal_flip
triangle_quality
local_volume_drift
total_volume_drift
region_lock
surface_distance
normal_deviation
```

## 12. Performans ve alternatifler

**Hipotez:** BMesh'i her collapse sırasında çağırmak, çalışma dizileri üzerinde
tek Python döngüsünden daha pahalı olacaktır. Bu henüz ölçülmemiştir.

Kabul edilmiş veri yolu:

1. Blender mesh'ini bir kez çalışma dizilerine al.
2. Collapse döngüsünü çekirdek veri yapılarında yürüt.
3. Sonucu bir kez Blender mesh'ine yaz.

CGAL v0.1 bağımlılığı değildir. Native çekirdek veya meshoptimizer ancak Faz 1
profili Python çekirdeğinin ürün hedefini karşılamadığını gösterirse yeniden
değerlendirilir.

Ortak vertex buffer kullanan index-only LOD yaklaşımının pratik örneği için:
[meshoptimizer simplification](https://github.com/zeux/meshoptimizer).

## 13. İleri faz hipotezleri

- Normal konisi, eğri bölgelerde göreli normal toleransı sağlayabilir; crease
  koruması yerine geçmez.
- UV seam, materyal ve sharp sınırları ileride kilit veya ağırlıklı ceza olarak
  taşınabilir.
- Progressive LOD için ileri collapse çifti yeterli olabilir; tersine oynatılan
  progressive mesh için daha zengin vertex-split kaydı gerekir.
- Katı polyhedral-envelope veya self-intersection koruması ayrı doğruluk modu
  olarak araştırılabilir.
- Delikli ve diğer açık mesh stratejisi üretim tesliminden önce zorunlu olarak
  yeniden ele alınacaktır. O inceleme yapılana kadar sanal cap veya boundary
  collapse mimarinin gizli bir parçası olarak varsayılmaz.
