# Phase 3 Handoff — Vertex Removal Tabanlı Blender Mesh Simplifier

> Aktif geliştirme dalı: `phase3-vertex-removal`
>
> Zorunlu taban commit: `d815812bb074e10bf64a88ac52cc061c97703fa3`
>
> Durum: Phase 3 dalı doğrudan bu commit'ten oluşturuldu. Bu belge
> `dd9bee3a619f8305cca4390199107120ff36036d` içinden ayrıca taşındı; o
> commit'teki başarısız Regional Surface uygulama kodu Phase 3 dalına alınmadı.
>
> Bağlayıcılık: Bu belge Phase 3 için kanonik geliştirme sözleşmesidir. Buradaki
> kararlar ölçümle açıkça değiştirilmedikçe implementasyon sırasında başka bir
> metrik, simplification primitive'i veya hacim politikasıyla ikame edilmemelidir.
>
> Uygulama durumu — 2026-08-11: Bölüm 15'teki sekiz dilim kodlandı ve otomatik
> çekirdek/Blender/paket testlerinden geçti. Foreground Blender görsel kontrolü
> ve tek-Undo kabulü hâlâ manuel kabul kapısıdır; ayrıntılı kanıt ve kalan işler
> Bölüm 18'dedir.

## 1. Geliştirme tabanı ve dal sözleşmesi

Sonraki geliştirmeler `phase3-vertex-removal` dalında ve
`d815812bb074e10bf64a88ac52cc061c97703fa3` commit'inin soyunda yapılmalıdır.
`main` dalındaki `dd9bee3` başarısız alan-yöntemi deneyi tarihsel kayıt olarak
kalır; Phase 3 için kod tabanı değildir.

Kök dizindeki `HANDOFF.md`, `d815812` anındaki iki aşamalı Volume Limit
uygulamasının tarihsel durumunu anlatır. İki belge çelişirse Phase 3
geliştirmesinde bu belge geçerlidir.

Taban commit'ten korunup yeniden kullanılacak altyapı:

* artımlı topology/adjacency ve kararlı face-slot kimlikleri,
* deterministik ve versioned candidate queue yaklaşımı,
* lokal candidate refresh frontier'i, stale-record güvenliği ve heap
  compaction ilkeleri,
* signed-volume, lokal patch-volume ve tam mesh-volume hesapları,
* topology/manifold, normal/orientation, triangle quality ve örneklemeli yüzey
  kontrolleri,
* preflight, transaction, tek commit/Undo ve Blender operatör/UI iskeleti,
* mevcut stopping-condition, test, diagnostics ve benchmark altyapısı.

`d815812` içindeki aşağıdaki davranışlar kabul edilmiş Phase 3 davranışı
değildir ve aynen sürdürülmemelidir:

* yönlü endpoint-preserving edge collapse simplification primitive'i,
* `(source, target)` yönlü QEM candidate sözleşmesi,
* `priority` ve `total` adlı iki aşamalı Volume Limit karar akışı,
* kabul edilen bölgeyi sonraki bütün aşamalar için kalıcı kilitleyen politika,
* global volume tolerance'ı candidate başına uygulayan karar,
* Phase A/Phase B geçişini Phase 3 pass sistemi gibi yorumlamak.

Her Phase 3 uygulama commit'i bu taban sözleşmesini korumalıdır. `dd9bee3`
veya başka bir başarısız deneyden kod alınması gerekirse bütün commit merge ya
da cherry-pick edilmemeli; gerekli parça diff üzerinden tek tek incelenip Phase
3 testleriyle yeniden doğrulanmalıdır.

## 2. Phase 3 amacı

Mevcut simplification primitive'ini:

```text
endpoint-preserving edge collapse
```

yerine:

```text
vertex removal + one-ring cavity retriangulation
```

olarak değiştir.

Bir vertex kaldırıldığında ona bağlı üçgenlerin oluşturduğu star çıkarılır.
Oluşan cavity, yeni vertex eklenmeden yalnız mevcut sınır vertex'leriyle yeniden
triangulate edilir. Kapalı üçgen 2-manifold mesh'te valence değeri `n` olan
geçerli bir removal, `n` eski triangle yerine `n - 2` triangle üretir ve toplam
triangle sayısını iki azaltır.

Mevcut half-edge/BMesh/topology ve Blender bridge altyapısını kaldırma. Değişen
şey ana veri yolu değil, simplification primitive'idir. Çalışan sistemi
gereksiz yere yeniden yazma.

Phase 3'ün temel amacı:

> **Hacim kontrollü, vertex-removal tabanlı, lokal zincirleme sadeleştirmeyi
> engelleyen ve pass bazında ilerleyen deterministik bir simplifier oluşturmak.**

İlk implementasyonda correctness, topology güvenliği, hacim davranışı ve
deterministik sonuçlar; ek heuristic'lerden veya global-optimum
triangulation'dan daha önceliklidir.

## 3. Açık kapsam dışı konular ve bilinen sınırlamalar

İlk Phase 3 implementasyonunun hedefi şunlar değildir:

* bütün olası cavity triangulation'larını exhaustive olarak enumerate etmek,
* triangulation için global optimum aramak,
* triangulation kalitesini ayrı ve pahalı bir optimizasyon problemine çevirmek,
* dinamik BVH veya yeni bir global/local self-intersection sistemi eklemek,
* triangle-cleanup veya edge-flip aşamasını aynı değişikliğe dahil etmek,
* açık/non-manifold mesh desteği eklemek,
* global hacim hatası aşan pass için arbitrary/non-prefix subset seçmek,
* subset-sum/knapsack benzeri removal kombinasyonu aramak,
* ters topology undo veya suffix rollback altyapısı geliştirmek,
* birden fazla replay, binary-search veya backtracking recovery yapmak,
* signed drift'e göre candidate önceliğini değiştiren lookahead/window
  scheduler eklemek,
* periyodik full-volume taramalı micro-pass/checkpoint heuristiği eklemek.

Mevcut kodda güvenilir bir self-intersection kapısı yoktur. Phase 3 yeni bir
intersection garantisi vermeyecektir. Topology açısından geçerli bir patch'in
uzaktaki etkilenmemiş geometriyle geometrik olarak kesişebilmesi **bilinen
sınırlama** olarak raporlanmalıdır; UI, dokümantasyon veya testler aksini iddia
etmemelidir. Yeni bir self-intersection çözümü bu Blender eklentisinin mevcut
kapsamı dışındadır.

Temel akış stabil olduktan sonra ayrı bir triangle-cleanup / edge-flip aşaması
değerlendirilebilir. Böyle bir aşama hacmi korumayı amaçlıyorsa her flip/cleanup
işlemi kendi lokal volume kontrolünden geçmelidir; bu gelecekteki çalışma Phase
3 acceptance ve bu Blender eklentisinin mevcut ürün kapsamına dahil değildir.
Ancak ayrı bir kapsam kararıyla yeniden açılabilir.

Bu eklentide kabul edilen bilinen risk ve trade-off'lar:

* Longest-valid-prefix, kabul edilen sıradaki en uzun prefix'i korur; bütün
  removallar arasındaki en büyük veya en kaliteli arbitrary subset'i garanti
  etmez.
* Daha sonraki signed-volume deltaları önceki drift'i düzeltebilecek olsa bile
  prefix dışında kaldıklarında kurtarılmaz.
* Kurtarılan prefix sonrasında işlem zorunlu olarak bittiği için
  `TARGET_RATIO` hedefi karşılanmayabilir ve başka geçerli bölgeler araştırılmadan
  kalabilir.
* Son başarısız pass'in büyük bölümü replay edilirse o pass'in hesap maliyeti en
  kötü durumda yaklaşık bir kez daha ödenebilir.
* Replay planı deterministik olarak yeniden üretilemez veya full-volume kontrolü
  beklenen sınırı doğrulamazsa kurtarılabilir görünen prefix yerine bütün pass
  kaybedilir.

Bu riskleri arbitrary subset search, ters undo, çoklu replay veya candidate
reordering ile çözmek bu Blender eklentisinin kapsamı dışındadır. İleride ancak
ayrı bir kullanıcı kararı, ölçüm ve acceptance sözleşmesiyle ele alınabilirler.

## 4. Vertex removal planı ve topology entegrasyonu

Bir candidate vertex çalışma mesh'i gerçekten değiştirilmeden önce mutasyonsuz
olarak simüle edilmelidir. Mevcut `CollapseDelta` yerine veya onun yanında,
mevcut mimariye doğal biçimde oturan bir `VertexRemovalPlan` benzeri sözleşme
kullanılabilir.

Plan en az şu bilgileri taşımalıdır:

* kaldırılacak kararlı `vertex_id`,
* winding ile sıralanmış one-ring/cavity boundary cycle,
* kaldırılan star'ın kararlı face-slot kimlikleri ve eski triangle'ları,
* yeni patch triangle'ları ve bunların yazılacağı face-slot kimlikleri,
* kaldırılan/eklenen edge'ler,
* etkilenen vertex ve candidate refresh frontier'i,
* lokal signed-volume farkı,
* candidate sıralamasında kullanılan geometric-error ve triangle-quality
  değerleri,
* deterministik triangulation kimliği/anahtarı.

Geçerli kapalı üçgen mesh'te removal iki triangle azalttığı için yeni face
kapasitesi ayırmak gerekmez. Önerilen en az müdahaleli davranış:

1. Kaldırılan star'ın face slot'larını kararlı biçimde sırala.
2. Sıralı ilk `n - 2` slot'u yeni patch triangle'ları için yeniden kullan.
3. Kalan iki slot'u dead yap.
4. Yeniden kullanılan her slot'un pass metadata'sını açıkça güncelle.

Simulation/apply kodu duplicate face, duplicate/degenerate triangle, edge
incidence, winding ve manifold invariant'larını mutasyondan önce kontrol
etmelidir. Apply sonrasında mevcut incremental adjacency yapıları yalnız lokal
delta üzerinden güncellenmeli; debug/test yolunda tam invariant doğrulaması
çalıştırılabilmelidir.

## 5. Cavity çıkarma ve sınırlı deterministik triangulation

Cavity triangulation ayrı bir optimizasyon problemi haline getirilmemelidir.
İlk hedef, deterministik sırada üretilen **ilk geçerli patch**'tir.

Temel strateji:

1. Incident triangle winding'inden tek ve sıralı one-ring boundary cycle çıkar.
2. Cycle başlangıcını ve dolaşım yönünü kararlı vertex kimlikleri ile
   canonical hale getir; hash/set iteration sırasına güvenme.
3. Deterministik birincil triangulation üret.
4. Patch'i topology, orientation, triangle-quality, local-volume ve etkinse
   geometric/surface kapılarından geçir.
5. Birincil triangulation başarısızsa deterministik sırada sınırlı sayıda
   alternatif dene.
6. İlk geçerli triangulation'ı candidate planı olarak kabul et ve daha iyi bir
   triangulation aramak için exhaustive taramaya devam etme.

Alternatif üretiminin üst sınırı açık, sonlu ve test edilebilir bir iç sabit veya
seçenek olmalıdır. Çok yüksek valence, canonical cycle üretilememe,
triangulation bütçesinin tükenmesi veya sayısal/geometrik kararsızlık halinde
candidate mesh'i değiştirmeden güvenli şekilde skip edilmelidir. En az şu ret
nedenleri diagnostics'te ayrılmalıdır:

```text
cavity_invalid
cavity_valence_limit
triangulation_exhausted
duplicate_or_degenerate
```

İlk sürümde exhaustive enumeration zorunlu değildir. Valence ve triangulation
bütçesi performans fixtures'larıyla ölçülmeden sınırsız büyütülmemelidir.

## 6. Her iki modda zorunlu candidate kapıları

Her `TARGET_RATIO` ve `VOLUME_LIMIT` candidate'ı en az şu kontrollerden
geçmelidir:

1. one-ring/cavity ve topology/manifold geçerliliği,
2. duplicate/degenerate face ve edge-incidence güvenliği,
3. patch winding/orientation geçerliliği,
4. minimum-angle ve triangle-quality kriterleri,
5. `V_original` referanslı lokal volume limiti.

Eski `collapse_normal_flip_reason`, eski ve yeni triangle'ları bire bir eşlediği
için doğrudan vertex-removal kapısı sayılamaz. `n` eski star triangle'ı ile
`n - 2` yeni patch triangle'ı için uygun bir patch-orientation kontrolü
tanımlanmalı; mevcut normal ve reference-surface yardımcıları mümkün olduğunca
yeniden kullanılmalıdır.

Mevcut geometric/surface error altyapısı korunmalıdır. Candidate önceliğindeki
`geometric_error`, değişmeyen orijinal yüzey referansına göre mevcut
örneklemeli yüzey-mesafesi metriğinin bbox diagonaline normalize edilmiş
değeridir. Referans yüzey bir kez kurulur; dinamik intersection BVH değildir.
Mevcut ayarlara göre hard surface-distance/normal-deviation koruması etkinse aynı
ölçüm ayrıca candidate rejection kapısı olarak uygulanır.

Triangle quality anahtarı, geçerli patch'ler arasında daha büyük minimum açıyı
öne alacak biçimde lower-is-better deterministik bir ceza üretmelidir. Örneğin
`triangle_quality = 60.0 - minimum_angle_deg` kullanılabilir. Buradaki değer
bir lower-is-better kalite anahtarıdır. Zorunlu
minimum-angle kapısı bu sıralama anahtarından bağımsız olarak her iki modda da
aktif kalır.

## 7. Vertex tabanlı deterministik candidate queue

Candidate queue artık edge-collapse tabanlı `(source, target)` yönlerine bağlı
olmamalıdır. Candidate kimliği kararlı çalışma-mesh'i `vertex_id`'sidir; vertex
indeksleri final compact aşamasına kadar değiştirilmemelidir.

Her güncel vertex candidate'ı için ilk geçerli `VertexRemovalPlan` üretilir veya
cache'ten alınır. Heap önceliği ağırlıklı tek skor değil, şu lexicographic
sıradır:

```text
abs(local_volume_delta)
→ geometric_error
→ triangle_quality
→ stable_vertex_id
```

* `abs(local_volume_delta)`, planın signed-volume farkının mutlak değeridir.
  Aynı mesh içinde `abs(V_original)` sabit olduğu için bu sıralama normalize
  lokal drift sıralamasıyla eşdeğerdir.
* `geometric_error`, Bölüm 6'daki normalize örneklemeli yüzey mesafesidir.
* `triangle_quality`, daha iyi minimum triangle açısını öne alan lower-is-better
  kalite anahtarıdır.
* `stable_vertex_id`, bütün sayısal eşitlikleri deterministik olarak çözer.

Version bilgisi stale-record doğrulaması için heap kaydında tutulabilir ancak
yukarıdaki kalite önceliğinin yerini alan gizli bir skor değildir.

Bir removal sonrasında bütün mesh yeniden değerlendirilmemelidir. Yalnızca
one-ring/cavity değişikliğinden etkilenmiş vertex candidate'ları invalid edilip
yeni version ile hesaplanmalıdır. Mevcut lazy stale-record, exact lokal
frontier ve heap-compaction ilkeleri vertex queue'ya uyarlanmalıdır.

Candidate'ın cached planı topology veya face-slot version'ı değişmişse stale
sayılmalı ve uygulanmadan önce yeniden simüle edilmelidir.

## 8. Pass koruması ve lokal zincirlemeyi engelleme

Vertex removal ile oluşturulan her yeni triangle, oluşturulduğu pass kimliğiyle
işaretlenmelidir. En az müdahaleli temsil:

```text
creation_pass_id[face_slot]
current_pass_id
```

Bir candidate vertex'in canlı incident face'leri arasında:

```text
creation_pass_id[face_slot] == current_pass_id
```

olan bir triangle varsa candidate o pass için atlanır. Bu skip kalıcı rejection
değildir; candidate yeni pass'te tekrar değerlendirilebilir.

Yeni pass başladığında `current_pass_id` artırılır. Önceki pass'te oluşturulan
triangle'ların metadata'sını temizlemek için bütün face dizisini taramak
gerekmez; yalnız güncel pass ile kimlik eşitliği koruma anlamına gelir. Böylece
önceki patch'ler yeni pass'te tekrar normal candidate bölgesi haline gelir.

## 9. Lokal ve global hacim sözleşmesi

Başlangıç mesh'inin signed hacmini `V_original` olarak sakla. Mevcut kapalı mesh
ve near-zero volume preflight sözleşmesini koru. Bütün oranların paydası:

```text
abs(V_original)
```

olmalıdır.

Full-mesh `V_original` ve `V_current` hesaplarında başlangıç mesh'inden türetilen
aynı sabit `volume_origin` kullanılmalıdır; başlangıç bounding-box merkezi uygun
bir seçimdir. Bu origin bütün run boyunca değişmemeli ve pass/replay sonucuna
göre yeniden hesaplanmamalıdır. Lokal patch delta hesabı hassasiyet için kendi
ortak lokal origin'ini kullanmaya devam edebilir.

### 9.1 Candidate başına lokal hacim kapısı

Silinen star ile oluşturulan patch için ortak lokal orijin kullanarak:

```text
delta_volume = signed_volume(new_patch) - signed_volume(old_star)
local_volume_error = abs(delta_volume) / abs(V_original)
```

hesapla. Her iki optimization mode'da kabul şartı:

```text
local_volume_error <= max_local_volume_drift
```

olmalıdır. Her candidate için bütün mesh hacmini yeniden hesaplama.

### 9.2 Yalnız pass sonunda global hacim kapısı

Global hacim limiti candidate bazında uygulanmamalıdır. Candidate kabulü
sırasında incremental current volume diagnostics için izlenebilir fakat şu
karar hiçbir vertex removal sırasında verilmemelidir:

```text
candidate_global_error <= max_total_volume_drift
```

Tamamlanmış pass sonunda canlı mesh triangle'ları üzerinden gerçek signed hacmi
yeniden hesapla:

```text
global_volume_error = abs(V_current - V_original) / abs(V_original)
```

Kabul şartı:

```text
global_volume_error <= max_total_volume_drift
```

Pass kabul edilirse incremental `VolumeState.current_closed_volume`, tam mesh
hesabından gelen `V_current` ile yeniden senkronize edilmelidir. Böylece lokal
delta toplamındaki floating-point birikimi sonraki pass'e taşınmaz.

Pass limiti aşarsa Bölüm 10'daki zorunlu `journal + longest-valid-prefix + tek
replay` recovery yolu çalıştırılır. Recovery geçerli bir prefix doğrularsa bu
prefix kabul edilir ve simplification yeni pass açılmadan sonlandırılır. Geçerli
prefix yoksa veya replay doğrulaması başarısızsa bütün pass rollback edilir ve
önceki kabul edilmiş mesh korunarak işlem sonlandırılır.

## 10. Checkpoint, rollback ve deterministik rebuild

Her pass başlangıcında güvenilir bir checkpoint oluşturulmalıdır. İlk
correctness implementasyonunda ters delta zinciri zorunlu değildir. Mevcut
mimariye en az müdahaleli snapshot en az şunları kapsamalıdır:

* canlı `tris`, `t_alive` ve `v_alive` durumu,
* alive triangle count,
* `creation_pass_id` ve güncel pass metadata'sı,
* accepted mesh'in current volume değeri,
* rollback'ten etkilenebilecek report/diagnostic sayaçları.

Vertex koordinatları removal sırasında değişmediği için gereksiz yere
kopyalanmamalıdır. Rollback'te snapshot geri yüklenir; topology adjacency,
candidate cache ve versioned vertex heap snapshot mesh'inden deterministik
olarak yeniden kurulabilir. Bu rebuild yalnız rollback ve doğal pass sınırları
gibi kontrollü noktalarda global olabilir; removal başına yapılmamalıdır.

Rollback edilen removallar nihai `accepted/removed` sayaçlarına dahil
edilmemelidir. İstenirse attempted ve committed pass/removal sayaçları ayrı
tutulmalıdır. Report, son korunan mesh'in gerçek triangle ve volume değerlerini
göstermelidir; ayrıca rollback edilen pass'in ölçülen global error değeri
diagnostics'te saklanabilir.

### 10.1 Zorunlu recovery: journal + longest-valid-prefix + tek replay

Global volume limitini aşan tamamlanmış pass doğrudan tamamen kaybedilmemelidir.
Pass sırasında kabul edilen removal sırasını taşıyan hafif bir recovery journal
tutulmalıdır. Her journal kaydı en az şunları içermelidir:

* `stable_vertex_id`,
* canonical boundary cycle,
* deterministik triangulation key,
* collision-free canonical plan signature: kullanılan face slot'ları ve yeni
  triangle indeks tuple'ları,
* kabul edilen `local_volume_delta`,
* kararlı sıradaki cumulative volume delta,
* failed pass'in `current_pass_id` değeri.

Python process-randomized `hash()` tek başına plan kimliği olarak
kullanılmamalıdır. Signature ya doğrudan canonical tuple olarak karşılaştırılmalı
ya da çakışma halinde canonical içeriği doğrulayabilen kararlı bir temsil
kullanmalıdır.

Journal heap record/version durumunu saklamaz. Versioned vertex heap normal pass
candidate seçimi içindir; recovery replay'i candidate queue'yu yeniden kurup
aynı pop sırasının kendiliğinden oluşmasını beklememelidir.

### 10.2 En uzun geçerli prefix seçimi

Signed cumulative drift monoton değildir; daha sonraki removal önceki drift'i
azaltabilir. Bu nedenle ilk limit aşımında kesme veya binary search yapılmamalı;
bütün journal prefix'leri lineer O(R) taranmalıdır.

Pass checkpoint hacmi `V_checkpoint`, ilk `j` kaydın deterministik toplamı
`cumulative_delta[j]` ise güvenlik paylı seçim:

```text
predicted_prefix_error[j] =
    abs(V_checkpoint + cumulative_delta[j] - V_original)
    / abs(V_original)

predicted_prefix_error[j]
    <= max_total_volume_drift - prefix_volume_guard
```

şartını sağlayan **en büyük `j`** değerini seçer. Ara prefix'lerin limiti aşmış
olması seçim açısından hata değildir; global karar yalnız kurtarılan tamamlanmış
prefix sonunda verilir.

`j == 0` ise kurtarılacak removal yoktur; pass başlangıç checkpoint'i korunur ve
simplification sonlandırılır.

### 10.3 Floating-point güvenlik payı

Journal delta toplamları kararlı kabul sırasıyla `math.fsum` veya eşdeğer
compensated summation kullanmalıdır. Kullanıcı toleransından bağımsız sabit
`1e-6` gibi bir pay kullanılmamalıdır.

Başlangıç correctness değeri olarak ölçek-duyarlı guard şu biçimde kurulabilir:

```text
sum_abs_delta = fsum(abs(delta) for delta in failed_pass_journal)
incremental_failed = V_checkpoint + fsum(delta for delta in failed_pass_journal)
observed_mismatch = abs(V_failed_full - incremental_failed)

guard_abs = max(
    observed_mismatch,
    32 * float64_epsilon * (abs(V_checkpoint) + sum_abs_delta),
)

prefix_volume_guard = guard_abs / abs(V_original)
```

`32` iç correctness sabitidir; UI ayarı değildir ve sınır fixture'larıyla
test edilmelidir. Existing near-zero preflight `volume_epsilon` değeri doğrudan
prefix guard yapılmamalıdır; farklı bir sayısal problemi temsil eder ve hacmi
ince mesh'lerde gereğinden fazla konservatif olabilir.

Guard yalnız replay başarısızlığı olasılığını azaltır. Nihai otorite her zaman
replay sonundaki full-mesh volume kontrolüdür. `max_total_volume_drift` guard'dan
küçükse geçerli recovery prefix'i olmadığı kabul edilmelidir.

### 10.4 Replay sözleşmesi

Replay adımları:

1. Failed pass'in başlangıç checkpoint'ini geri yükle.
2. Checkpoint'in önceki pass metadata'sından failed pass'in aynı
   `current_pass_id` değerini yeniden etkinleştir.
3. Heap'ten candidate pop etme; seçilen prefix'in journal kayıtlarını özgün kabul
   sırasıyla doğrudan tüket.
4. Her `stable_vertex_id` için one-ring/cavity ve triangulation'ı mevcut replay
   mesh'i üzerinde yeniden üret.
5. Current-pass generated-face koruması dahil bütün topology, orientation,
   quality, local-volume ve etkin geometric/surface kapılarını yeniden çalıştır.
6. Yeniden üretilen canonical plan signature'ı journal kaydıyla tam eşleştir.
7. Yalnız eşleşen ve bütün kapılardan geçen removal'ı fixed face-slot policy ile
   uygula; yeni patch'i aynı `current_pass_id` ile işaretle.

Bir removal geçerli olsa bile farklı boundary, triangulation veya face-slot planı
üretiyorsa sessizce kabul edilmemeli ve journal entry atlanarak sonraki kayda
geçilmemelidir. Bu durum determinism/correctness ihlalidir; replay iptal edilir,
pass checkpoint'i geri yüklenir ve simplification sonlandırılır.

Apply sırasında exception, assertion, cancellation veya stale plan algılanırsa
aynı fail-safe davranış kullanılmalıdır. Mümkün olan bütün patch invariant'ları
mutasyondan önce doğrulanmalıdır.

### 10.5 Replay sonu kabul veya fail-safe rollback

Prefix replay tamamlandıktan sonra:

1. Full topology/manifold invariant'larını doğrula.
2. Aynı sabit `volume_origin` ile full mesh signed volume hesapla.
3. Normal pass acceptance ile aynı global-limit karşılaştırma yardımcısını
   kullan.
4. Limit içindeyse prefix'i kabul et, incremental volume state'i full değerle
   senkronize et ve simplification'ı sonlandır.
5. Limit aşılıyorsa veya herhangi bir doğrulama başarısızsa checkpoint'e dön ve
   simplification'ı sonlandır.

Yalnız **bir replay** denenir. Daha kısa prefix aramak için ikinci replay,
binary-search veya backtracking yapılmaz. Başarılı recovery sonrasında da yeni
pass açılmaz.

### 10.6 Report ve sayaç semantiği

Failed pass'in ilk denemesi ile replay aynı committed sayaçlara iki kez
yazılmamalıdır. En az şu ayrımlar korunmalıdır:

```text
attempted_removals
committed_removals
replayed_removals
salvaged_prefix_length
failed_pass_global_error
prefix_predicted_global_error
final_full_volume_error
recovery_status
```

`recovery_status` en az `not_needed`, `salvaged`, `no_valid_prefix`,
`plan_mismatch`, `replay_validation_failed` ve `full_volume_failed` sonuçlarını
ayırt edebilmelidir. Nihai triangle count, achieved ratio ve volume error yalnız
korunan mesh'i göstermelidir. Prefix salvage nedeniyle duran run mevcut
`total_volume_limit_reached` stop reason'ını kullanmalı; `recovery_status =
salvaged` ve `salvaged_prefix_length` sonucu tam rollback'ten ayırmalıdır.

## 11. Her iki optimization mode için pass akışı

Pass tabanlı scheduler hem `TARGET_RATIO` hem `VOLUME_LIMIT` için kullanılır.
Her pass başında checkpoint alınır ve yeni `current_pass_id` etkinleştirilir.

### 11.1 `TARGET_RATIO`

1. Geçerli vertex removalları deterministik sırayla uygula.
2. Hedef triangle ratio'ya ulaşıldığı anda yeni removal kabul etmeyi durdur.
3. Mevcut pass'i tamamlanmış kabul et.
4. Tam mesh hacmini yeniden hesaplayıp pass-sonu global volume kontrolünü yap.
5. Limit içindeyse pass'i kabul et ve `target_reached` ile bitir.
6. Limit aşılmışsa Bölüm 10'daki tek prefix-recovery denemesini çalıştır.
7. Prefix kurtarılırsa onu kabul et fakat yeni pass açma; hedef karşılanmadıysa
   `target_reached` değil volume-limit recovery stop reason ile bitir.
8. Recovery başarısızsa bütün pass'i rollback et, önceki kabul edilmiş mesh'i
   koru ve volume-limit stop reason ile bitir.

Triangle sayısı her removal'da iki azaldığı için hedef tam yakalanamayabilir.
Mevcut target-ratio sözleşmesi korunarak hedefe ilk eşit/alt değerde durulmalı ve
gerçek achieved ratio raporlanmalıdır.

Hedefe ulaşılmadan pass candidate'ları tükenirse pass, o ana kadarki removallar
ile tamamlanır ve global hacim kontrolünden geçer. Kabul edilen pass sonrasında
yeni pass açılabilir; `removed_count == 0` olduğunda quality/no-progress stop
reason ile bitirilir.

### 11.2 `VOLUME_LIMIT`

1. Pass içinde geçerli candidate/progress kaldığı sürece removal uygula.
2. Candidate kalmadığında pass'i tamamla ve tam global hacim kontrolünü yap.
3. Limit içindeyse pass'i kabul et, volume state'i tam değerle senkronize et ve
   önceki patch'leri açan yeni pass başlat.
4. Limit aşılmışsa Bölüm 10'daki tek prefix-recovery denemesini çalıştır.
5. Prefix kurtarılırsa onu kabul et, volume state'i full değerle senkronize et ve
   yeni pass açmadan bitir.
6. Recovery başarısızsa bütün pass'i rollback et ve son kabul edilmiş mesh'i
   koruyarak bitir.
7. Tamamlanmış bir pass'te `removed_count == 0` ise kesin olarak bitir.

`VOLUME_LIMIT` triangle ratio'yu stop target olarak kullanmaz.

### 11.3 Kuyruk tükenmesi ve safety limit

`removed_count == 0` her iki mod için kesin stop condition'dır. İlk correctness
sürümünde ölçülmemiş bir minimum-progress oranı geçerli sonucu sessizce
değiştirmemelidir. Sonsuz döngüye karşı doğal ve deterministik üst sınır olarak:

```text
max_passes <= initial_live_vertex_count
```

kullanılabilir; çünkü kabul edilmiş ve ilerleyen her pass en az bir vertex
kaldırır ve yeni vertex eklenmez. Safety limit gerçekleşirse başarılı
tamamlanma gibi gösterilmemeli, ayrı warning/stop reason raporlanmalıdır.

Benchmark sonlarında çok sayıda tek-removal pass görülürse minimum pass progress
veya daha düşük ürün safety limiti ancak ölçüm ve kullanıcı kabulünden sonra
ayrı bir performans kararı olarak eklenmelidir.

## 12. Beklenen ana akış

```text
store V_original and immutable reference surface
build topology and versioned vertex candidates

start pass
→ create checkpoint
→ increment current_pass_id

candidate vertex
→ reject/skip if stale and rebuild locally
→ inspect ordered one-ring and cavity boundary
→ skip for this pass if an incident face was created in current_pass_id
→ generate primary deterministic triangulation
→ if invalid, try bounded deterministic alternatives
→ validate topology / orientation / minimum angle / triangle quality
→ compute local signed-volume delta and apply local volume gate
→ evaluate geometric/surface error and enabled surface gates
→ apply vertex removal using fixed face slots
→ tag new patch with current_pass_id
→ refresh only affected vertex candidates
→ continue until mode-specific pass completion

pass complete
→ recompute full mesh signed volume
→ compare global error with V_original
→ if accepted, resync incremental volume state
→ if accepted and more work is needed, start a new unlocked pass
→ if rejected, scan journal linearly for longest guarded valid prefix
→ restore checkpoint and replay that prefix directly from stable vertex ids
→ revalidate every plan and require canonical plan-signature equality
→ recompute full topology and volume after replay
→ if prefix is valid, accept it and stop without opening a new pass
→ otherwise restore checkpoint and stop
```

## 13. Diagnostics ve raporlama

Mevcut debug/statistics sistemine doğal biçimde en az şu bilgiler eklenmeli veya
uyarlanmalıdır:

* current/completed/accepted pass sayısı,
* attempted ve committed removed vertex sayısı,
* pass başına `removed_count`,
* local-volume rejections,
* current-pass generated-patch skips,
* cavity/valence/triangulation-budget skips,
* topology/orientation/quality/geometric rejections,
* stale vertex candidate pop ve lokal refresh sayıları,
* original, incremental ve full-recomputed current volume,
* local ve global volume error,
* accepted pass sonunda incremental/full volume farkı,
* rollback sayısı ve rollback edilen pass'in global error değeri,
* journal record sayısı ve prefix scan süresi,
* selected/salvaged prefix uzunluğu,
* replayed removal sayısı ve replay süresi,
* recovery status ve plan-signature mismatch sayısı,
* prefix predicted error, floating-point guard ve final full-volume error,
* pass süresi ve candidate/triangulation deneme sayısı,
* safety-limit stop/warning durumu.

UI gereksiz yere karmaşıklaştırılmamalı. Detaylı sayaçlar console/test report'ta
kalabilir; UI son mesh sonucu, stop reason, achieved ratio ve gerçek final
volume error'ı doğru göstermelidir. Eski `priority/total collapse` ve kalıcı
region-lock dili kaldırılmalı veya yeni pass sözleşmesine uyarlanmalıdır.

## 14. Performans kararları

İlk implementasyonda şu sınırlar korunmalıdır:

* Her removal sonrası global topology, candidate veya full-volume rebuild yapma.
* Versioned vertex heap ve exact lokal refresh frontier kullan.
* Candidate plan/geometric evaluation sonucunu topology version'ı geçerli olduğu
  sürece cache'le; stale planı uygulamadan önce yeniden simüle et.
* Her candidate için full mesh volume hesaplama.
* Triangulation deneme sayısını ve high-valence maliyetini sınırla.
* Static original-surface reference'ı yeniden kullan; self-intersection için
  dinamik BVH ekleme.
* Failed pass sırasında journal kaydı eklemeyi bounded-valence plan başına lokal
  tut; journal belleği canonical plan-signature boyutu nedeniyle
  `O(sum accepted patch sizes)`, valence sınırı altında `O(R * max_valence)`
  olmalıdır.
* Recovery'de heap rebuild/pop yapma; journal prefix'ini doğrudan replay et.
* Yalnız son başarısız pass için ve yalnız bir replay çalıştır; başarılı prefix
  sonrasında yeni candidate heap kurma çünkü simplification bitecektir.
* Snapshot/rebuild yolunu correctness için kullan; operation-log, inverse undo
  veya çoklu replay optimizasyonu bu eklentinin kapsamına dahil değildir.
* Sonlarda çok az ilerleyen pass'leri diagnostics ile görünür yap; temel akış
  stabil olmadan sonucu değiştiren heuristic ekleme.

## 15. İlk uygulama dilimleri

Phase 3 tek ve geri alınması zor bir commit yerine bağımsız doğrulanabilir
dilimlerle uygulanmalıdır:

1. `VertexRemovalPlan`, ordered one-ring/cavity çıkarma ve mutasyonsuz simulation.
2. Deterministik bounded triangulation ve patch topology/orientation/quality
   kapıları.
3. Fixed face-slot apply, lokal adjacency update ve topology invariant testleri.
4. Lokal/global volume kapıları ve incremental/full volume senkronizasyonu.
5. Versioned vertex heap, deterministic priority tuple ve exact lokal refresh.
6. `creation_pass_id`, iki modlu pass scheduler ve checkpoint/rollback.
7. Recovery journal, guarded longest-valid-prefix seçimi, direct replay ve
   fail-safe full-volume doğrulaması.
8. Report/UI/diagnostics uyarlaması, performance fixtures ve Blender acceptance.

Her dilim kendi testlerini geçmeli ve bir sonraki dilim önceki acceptance
sözleşmesini bozmamalıdır.

## 16. Zorunlu acceptance kriterleri

Otomatik testler en az aşağıdakileri kanıtlamalıdır:

* edge-collapse primitive'i Phase 3 ana akışında kullanılmaz,
* ordered one-ring ve canonical triangulation tekrarlı çalıştırmalarda aynıdır,
* tetrahedron gibi duplicate opposite face üreten removal güvenli reddedilir,
* dörtgen cavity gibi birden fazla diagonal içeren fixture deterministik sonuç
  verir,
* non-convex/non-planar geçersiz cavity ya deterministik geçerli patch üretir ya
  da mesh'i değiştirmeden açık nedenle skip edilir,
* high-valence/triangulation bütçesi mesh'i değiştirmeden güvenli tükenir,
* her kabul edilen removal topology/manifold invariant'larını korur,
* orientation ve minimum-angle/triangle-quality kapıları iki modda da aktiftir,
* lokal volume sınırı iki modda `V_original` referansıyla uygulanır,
* global volume sınırı candidate başına uygulanmaz,
* pass içinde geçici global overage oluşup pass sonunda toparlanan fixture
  candidate bazında yanlış reddedilmez,
* pass sonunda full volume kabul sınırındaysa pass kabul edilir ve incremental
  state tam değerle senkronize edilir,
* journal cumulative delta toplamı kararlı sırada compensated summation kullanır,
* signed drift'in non-monotonic olduğu fixture'da bütün prefix'ler lineer taranır
  ve ilk geçerli değil en büyük guard'lı geçerli prefix seçilir,
* prefix seçiminde ölçek-duyarlı floating-point guard uygulanır ve guard normal
  global acceptance helper'ının yerini almaz,
* replay heap pop sırasından değil journal'daki `stable_vertex_id` sırasından
  doğrudan yürür,
* replay her removal için bütün kapıları yeniden çalıştırır ve canonical
  plan-signature eşitliğini zorunlu tutar,
* replay aynı failed-pass kimliği ve aynı deterministic fixed face-slot policy ile
  özgün prefix mesh'ini yeniden üretir,
* plan mismatch veya replay validation hatasında hiçbir journal entry atlanmaz;
  byte-equivalent checkpoint durumuna dönülür,
* replay sonunda full topology ve aynı sabit `volume_origin` ile full volume
  doğrulanır,
* doğrulanmış prefix kabul edilir, incremental volume state full değerle
  senkronize edilir ve yeni pass açılmadan işlem sonlandırılır,
* full-volume doğrulaması başarısızsa ikinci replay denenmeden byte-equivalent
  checkpoint durumuna dönülür,
* geçerli prefix bulunmayan global-overage pass tamamen rollback edilir,
* failed-pass, replay ve committed removal sayaçları birbirine karışmaz veya iki
  kez sayılmaz,
* current-pass patch'e incident candidate aynı pass'te skip edilir ve sonraki
  pass'te yeniden uygun olabilir,
* `TARGET_RATIO` hedefe pass ortasında ulaştığında pass-sonu kontrolü çalışır,
* `TARGET_RATIO` prefix recovery sonrasında hedef sağlanmıyorsa doğru
  volume-limit stop reason ve gerçek achieved ratio raporlanır,
* `VOLUME_LIMIT` no-progress, recovery veya rollback koşulunda kesin sonlanır,
* `removed_count == 0` ve max-pass safety yolu sonsuz döngüyü engeller,
* incremental lokal refresh candidate seti kontrollü fixture'da full rebuild ile
  aynı güncel sonucu verir,
* tekrarlı çalıştırmalar byte-deterministik compact mesh ve aynı report üretir,
* exception/iptal/rollback Blender transaction ve tek commit/Undo sözleşmesini
  bozmaz,
* test veya UI self-intersection garantisi iddia etmez,
* arbitrary subset, reverse topology undo, suffix rollback, multiple replay,
  drift-aware reordering ve periyodik full-volume micro-pass yolu ürün koduna
  eklenmez.

Mevcut eski testlerin geçmesi yalnız regression tabanıdır; Phase 3 primitive,
pass order, protection, rollback, mode ayrımı ve determinism için yeni
adversarial testler zorunludur.

## 17. Implementasyon sonrası kısa teknik rapor

Implementasyon tamamlandığında kısa ve somut olarak şunları raporla:

* edge-collapse akışında ne değişti,
* hangi mevcut bileşenler korundu ve hangileri vertex tabanlı hale getirildi,
* vertex removal + cavity retriangulation nerede implement edildi,
* pass protection, `creation_pass_id`, checkpoint ve rollback nasıl çalışıyor,
* candidate sıralaması ve versioned vertex heap nasıl çalışıyor,
* triangulation stratejisi ve alternatif deneme bütçesi hangi seviyede tutuldu,
* lokal/global volume kontrolleri ve full-volume resync nasıl uygulanıyor,
* failed-pass journal, longest-valid-prefix, floating-point guard, direct replay
  ve plan-signature doğrulaması nasıl çalışıyor,
* recovery'nin neden tek replay ile sınırlandığı ve prefix kabulünden sonra neden
  yeni pass açılmadığı,
* iki optimization mode'un stop davranışı nasıl ayrılıyor,
* bilinen sınırlamalar; özellikle self-intersection, arbitrary subset,
  inverse-undo, multiple-replay ve drift-aware scheduling kapsam dışı kararları,
* önemli performans kararları, benchmark sonuçları ve kalan foreground Blender
  acceptance adımları.

## 18. Uygulama kaydı ve doğrulama — 2026-08-11

### 18.1 Tamamlanan geliştirme dilimleri

Bu bölüm mevcut çalışma ağacındaki Phase 3 uygulamasının durum kaydıdır. Bölüm
1–17'deki sözleşmeyi değiştirmez.

| Dilim | Durum | Uygulama/kanıt |
|---|---|---|
| 1. Plan ve cavity | Otomatik doğrulandı | `core/topology.py` içindeki `VertexRemovalPlan`, `ordered_one_ring()` ve mutasyonsuz `vertex_removal_plans()` |
| 2. Bounded triangulation ve kapılar | Otomatik doğrulandı | Canonical cycle, bounded deterministik ear clipping, duplicate/degenerate, edge-incidence, patch-orientation ve minimum-angle kontrolleri |
| 3. Fixed-slot apply | Otomatik doğrulandı | İlk `n - 2` kararlı face slot'u yeniden kullanılıyor, iki slot dead oluyor; lokal adjacency ve full invariant testleri geçiyor |
| 4. Hacim | Otomatik doğrulandı | Lokal patch delta, sabit bbox-merkezli `volume_origin`, pass-sonu full volume ve incremental/full resync |
| 5. Vertex heap | Otomatik doğrulandı | `VertexCandidateHeap`; öncelik `abs(delta) → geometric error → triangle quality → stable vertex id`; lazy stale kayıt ve exact lokal refresh |
| 6. Pass/checkpoint | Otomatik doğrulandı | `creation_pass_id`, iki modlu scheduler, snapshot/restore ve `initial_live_vertex_count` safety limiti |
| 7. Prefix recovery | Otomatik doğrulandı | Compensated prefix toplamı, ölçek-duyarlı guard, en uzun geçerli prefix, stable-id direct replay ve signature fail-safe |
| 8. Report/UI/paket | Otomatik kısmı doğrulandı | Yeni removal/pass/recovery alanları, eski priority/total ve region-lock UI dilinin kaldırılması, 0.3.0 ZIP kurulum testi; foreground kabul bekliyor |

### 18.2 Ana akışta yapılan teknik değişiklikler

Aktif `simplify()` akışı artık `Topology.simulate(source, target)` veya
`Topology.apply(CollapseDelta)` çağırmaz. Otomatik test, iki eski edge-collapse
metodunu hata verecek şekilde geçici olarak değiştirip Phase 3 simplification'ın
yine tamamlandığını doğrular. Eski directional QEM yardımcıları yalnız tarihsel
regression test altyapısı olarak korunmuştur; Phase 3 candidate üretimi,
önceliği veya apply yolunda kullanılmaz.

Bir removal için incident face winding'inden tek yönlü one-ring çıkarılır ve
yalnız rotasyonla canonical hale getirilir; cycle ters çevrilmez. Projected
polygon basit ve sayısal olarak geçerliyse ear-clipping seçenekleri kararlı
sırada, `max_triangulation_attempts` bütçesi içinde üretilir. İlk bütün
topology/orientation/quality/local-volume ve etkin surface kapılarından geçen
patch seçilir. Tetrahedron karşı yüzünü duplicate eden plan mesh'e dokunmadan
reddedilir; yüksek valence bütçesi de güvenli skip üretir.

Apply, sıralı kaldırılan star slot'larının ilk `n - 2` tanesini patch için
yeniden kullanır ve kalan iki slot'u dead yapar. Yeni slot'lar
`current_pass_id` ile işaretlenir. Aynı pass'te bu yüzlerden birine incident
candidate skip edilir; yeni pass kimliği eski patch'leri tarama/temizleme
gerektirmeden yeniden uygun yapar. Candidate refresh yalnız patch çevresindeki
etkilenen vertex kümesine uygulanır; kontrollü testte incremental current-record
kümesi full heap rebuild ile aynıdır.

Her pass başında topology, alive-mask, face içeriği, `creation_pass_id` ve hacim
checkpoint'i alınır. Candidate'larda yalnız `abs(local_volume_delta) /
abs(V_original)` kapısı uygulanır. Global limit pass sonunda aynı sabit
`volume_origin` ile full signed-volume hesabına uygulanır. Kabul edilen pass'te
incremental state full değerle senkronize edilir.

Global limiti aşan pass için journal, canonical plan signature ve compensated
cumulative delta taşır. Bütün prefix'ler lineer taranır; signed drift monoton
kabul edilmez. Seçilen en uzun guard'lı prefix checkpoint'ten aynı pass kimliği
ile, heap kullanmadan stable vertex sırasından bir kez replay edilir. Her plan
yeniden üretilir, bütün kapılardan geçer ve signature tam eşleşir. Mismatch,
validation veya final full-volume hatası journal entry atlamadan checkpoint'e
döner. Başarılı prefix full hacimle resync edilir ve yeni pass açılmadan
`total_volume_limit_reached` ile biter.

`TARGET_RATIO`, hedefe pass ortasında ulaşsa bile pass-sonu global kontrolü
çalıştırır. `VOLUME_LIMIT` ratio hedefi kullanmaz ve kabul edilen pass sonrasında
önceki patch'leri açan yeni pass başlatır. Her iki modda sıfır-removal pass
`no_progress`; safety sınırı ise ayrı `pass_safety_limit` sonucudur.

### 18.3 Diagnostics ve UI sonucu

`SimplifyReport` attempted/committed/replayed removalları, selected ve salvaged
prefix uzunluklarını, pass sayılarını ve removal dağılımını, rollback/recovery
durumunu, plan mismatch'i, guard/predicted/final full-volume error değerlerini ve
ret nedenlerini ayrı taşır. Rolled-back ilk deneme committed sayaçlarına yazılmaz;
replay de committed removalları ikinci kez saymaz. UI yalnız son triangle/ratio,
gerçek volume drift, pass/removal özeti ve gerekli recovery sonucunu gösterir.

Eski `priority collapse`, `total collapse`, independent-region ve kalıcı
region-lock ürün dili ayarlar, panel ve operatör mesajlarından kaldırıldı.
`Volume Limit` artık belgelenen pass-sonu global-volume sözleşmesini ifade eder.

Candidate priority'deki geometric error her modda immutable original BVH
referansına dayanır. Hard surface gate etkinse kullanıcının distance threshold'u
ile mevcut yoğun adaptive grid ve normal-tie yolu aynen çalışır. Hard gate kapalı
`VOLUME_LIMIT` yolunda priority ölçümü için bbox diagonalinin en fazla %5'i
aralıklı bounded grid ve yalnız-distance BVH sorgusu kullanılır. Bu `%5` ret
toleransı veya UI ayarı değildir; yalnız sıralama örnekleme yoğunluğudur. Bu
karar 108-triangle shape-off ölçümünde core süreyi 13.872538 saniyeden 1.753859
saniyeye indirdi; topology, local/global volume ve final full-volume kapıları
değişmedi.

### 18.4 Otomatik doğrulama özeti

2026-08-11 tarihinde aşağıdaki sonuçlar alındı:

* Python çekirdek paketinde topology, volume, gates, legacy-regression ve Phase 3
  simplify scriptleri toplam 41 case ile geçti.
* Blender 5.0.1 background koşularında preflight/transaction 16 case, gerçek BVH
  geometry 9 case, simplify 1 case ve operatör 11 case geçti.
* 0.3.0 ZIP için install/enable/disable testi geçti. Önceki kurulumdan kalan
  `core/surface.py`, Blender add-on remove + temiz yeniden kurulum sonrasında
  yok; kurulu Python dosya seti ZIP ile eşleşiyor.
* Adversarial recovery testleri non-monotonic prefix seçimini, tek direct replay
  ile salvage'ı, plan mismatch'te byte-equivalent checkpoint dönüşünü ve
  `TARGET_RATIO` recovery sonrası doğru volume stop reason'ını kapsıyor.
* Aynı input/options tekrarı compact vertex/triangle byte dizileriyle aynı
  `SimplifyReport` sonucunu üretiyor. Süre ölçümleri deterministik rapordan ayrı
  `SimplifyStats` diagnostics'inde tutuluyor.

Son paket doğrulamasında çalıştırılan temel komutlar:

```powershell
python tests\test_core_topology.py
python tests\test_core_volume.py
python tests\test_core_gates.py
python tests\test_core_qem.py
python tests\test_core_simplify.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python tests\run_blender_tests.py
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python tests\test_blender_geometry.py
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python tests\test_blender_simplify.py
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python tests\test_addon_operator.py
```

### 18.5 Performans sorununun kök nedeni ve korunan sözleşme

50.000 triangle / 25.002 vertex / yaklaşık 75.000 edge olan humanoid girdisinde
ilk candidate queue kurulurken her vertex planı `set(self.edge_tris)` ile global
edge haritasının tamamını kopyalıyordu. Yalnız ilk queue kurulumu yaklaşık
`25.002 × 75.000 = 1.875.150.000` edge-set insert işlemine çıkıyordu. Blender
operatörü foreground ve senkron Python yürüttüğü için bu sırada pencerenin cevap
vermemesi bir deadlock değil, tek çekirdeği dolduran bu quadratic hot path idi.

2026-08-11 hızlandırma dilimi aşağıdaki sonucu-koruyan değişiklikleri uygular:

* Global edge-set kopyası kaldırıldı. Removed/added edge farkı yalnız cavity'nin
  eski ve yeni local edge kümeleri ile mevcut edge-map membership sorgularından
  hesaplanıyor.
* Deterministik ear-clipping sırası değişmeden triangulation planları lazy
  üretiliyor. İlk bütün kapılardan geçen plan bulunduğunda sonraki alternatifler
  artık üretilmiyor.
* Versioned heap'ten çıkan güncel plan, vertex aynı pass'te oluşturulmuş bir
  patch'e incident değilse yeniden BVH/topology hesabı yapılmadan kullanılıyor.
  `current_pass_patch` kontrolü pop anında korunuyor; `apply_vertex_removal`
  removed-face içeriğini ve local topology'yi tekrar doğruluyor. Recovery replay
  yolu ise planı hâlâ baştan üretip canonical signature ile tam eşleştiriyor.
* Blender nearest-BVH sonuçları exact `(x, y, z)` anahtarıyla, yaklaşık eşleme
  yapmadan bounded cache'e alınıyor. Sharp-edge normal tie sorgusu candidate
  normaline bağlı olduğu için cache kapsamına alınmadı.

Baseline `HEAD` ile optimize edilmiş kodun target ve salvage core regresyon
fixture'ları byte-level mesh SHA-256 kontrolünden geçiyor. Ayrıca benchmark'taki
108 ve 972 triangle sonuçlarının full output fingerprint'leri baseline ile tam
eşleşiyor. Candidate sırası, volume/surface/quality eşikleri, pass/recovery
sözleşmesi veya final mesh sonucu hız uğruna değiştirilmedi.

### 18.6 Önce/sonra performans ölçümü

Blender 5.0.1, shape-off, local/global limit `%100`, bir warm-up ve bir ölçülen
tekrar ile alınan baseline sonucu:

| Fixture | Input → final triangle | Core süre | Attempted/committed | Pass accepted/completed | Heap push/pop/stale | Max valence | Refresh degree scan | Recovery |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `closed_cube_108_triangles.obj` | 108 → 6 | 1.750797 s | 52/51 | 8/9 | 255/255/203 | 9 | 3,966 | `no_valid_prefix` |
| `closed_cube_972_triangles.obj` | 972 → 4 | 37.191608 s | 484/484 | 16/17 | 3,503/3,503/3,019 | 9 | 50,355 | `not_needed` |

İki noktalı ampirik core-time exponent `1.391` çıktı. Bu yalnız bir ölçülen tekrar
olduğu için tek başına production timing sonucu değildir. Aynı input, options,
Blender ve warm-up/ölçüm düzenindeki optimize sonuç:

| Fixture | Baseline core | Optimize core | Hızlanma | Output fingerprint |
|---|---:|---:|---:|---|
| `closed_cube_108_triangles.obj` | 1.750797 s | 0.556711 s | 3.145× | tam eşleşti |
| `closed_cube_972_triangles.obj` | 37.191608 s | 10.988322 s | 3.385× | tam eşleşti |

Optimize iki noktalı ampirik exponent `1.357` oldu. Ayrıntılı artifacts:

```text
results/performance/phase3-hotpath-20260811/
```

Kullanıcının foreground denemesindeki `Volume Limit`, local `0.001`, total
`0.001`, shape-off ayarına karşılık gelen en büyük izinli fixture ayrıca
ölçüldü. UI iki ondalık gösterse de `0.001` oranı `%0,1` drift limitidir:

| Fixture | Input → final triangle | Core | Operator | Final drift | Recovery |
|---|---:|---:|---:|---:|---|
| `closed_cube_10092_triangles.obj` | 10.092 → 5.616 | 26.887395 s | 27.455475 s | %0,0998 | `salvaged` |

Bu benchmark bir warm-up + bir measured run ile toplam 56,9 saniyede tamamlandı.
Artifacts:

```text
results/performance/phase3-hotpath-10092-20260811/
```

Bu hızlandırma diliminde 10.092 triangle üzerindeki meshler benchmark için
kullanılmadı. Her benchmark Blender süreci 170 saniyelik hard watchdog altında
çalıştırıldı; böylece hiçbir benchmark 3 dakika sınırını aşamadı. Tek ölçülen
tekrar nedeniyle değerler kabul edilmiş bir production SLA değil, aynı makinede
alınmış kontrollü karşılaştırma ve üst-boyut smoke sonucudur.

### 18.7 Paket ve kalan manuel kabul kapısı

Paket yolu:

```text
dist/low-poly-mesh-optimizer-0.3.0.zip
```

Son doğrulanan paket boyutu `36,077` byte, SHA-256 değeri:

```text
E1A8A0ECB258850D94C86371B6E786D7EA4612953FDC8F3DC4ED1B3DCCFB8AE7
```

Paket install/enable/disable testinden geçti; ardından gerçek Blender 5.0
kullanıcı profiline temiz biçimde yeniden kurulup etkinleştirildi,
`userpref.blend` kaydedildi ve yeni background başlangıcında operatörün kayıtlı
olduğu doğrulandı.

Foreground Blender'da hâlâ kullanıcı kabulü gereken adımlar:

1. Add-on'u etkinleştirip kapalı triangulated bir kopya mesh üzerinde
   `Triangle Target` ve `Volume Limit` modlarını ayrı çalıştır.
2. Son triangle count, achieved ratio, gerçek volume drift, pass/removal ve
   recovery özetinin panel/Info mesajıyla uyumlu olduğunu görsel olarak kontrol
   et.
3. İşlemden hemen sonra bir kez Undo yap; mesh'in işlem öncesi haline tek adımda
   döndüğünü doğrula.
4. Silüet, shading ve olası uzaktaki self-intersection'ı görsel olarak incele.
   Bu kontrol yeni bir self-intersection garantisi değildir; Bölüm 3'teki bilinen
   sınırlama devam eder.

Foreground tek-Undo ve görsel kontrol geçmeden Phase 3 için tam interaktif kabul
iddia edilmemelidir. Arbitrary subset, inverse/suffix undo, multiple replay,
drift-aware scheduler, periyodik micro-pass ve yeni self-intersection çözümü hâlâ
kapsam dışıdır.
