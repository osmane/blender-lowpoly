# Faz 1 — v0.1 Uygulama Planı

> Statü: **Faz 0 ve Dilim 1–6 tamamlandı; Dilim 7 uygulandı, foreground manuel kabul bekliyor**
>
> Önkoşul: `PHASE0-VALIDATION-PLAN.md` içindeki Faz 0A ve Faz 0B bitiş
> kapıları tamamlanmış, açık eşik/default kararları sonuçlarla dondurulmuş
> olmalıdır.

Gezinme: [`HANDOFF.md`](../HANDOFF.md) · [`Mimari`](ARCHITECTURE.md) ·
[`Faz 0 planı`](PHASE0-VALIDATION-PLAN.md)

## Uygulama durumu — 2026-08-10

- **Dilim 1 tamamlandı:** Blender preflight, immutable snapshot, tek commit,
  shared-data split ve exception/cancel sıfır-commit davranışı `15` background
  vakasında geçti.
- **Dilim 2 tamamlandı:** canlılık maskeleri, adjacency, link condition, yönlü
  collapse simülasyonu/apply ve manifold invariantları `4` çekirdek vakasında
  geçti.
- **Dilim 3 tamamlandı:** triangle plane quadrics, vertex başına 10 elemanlı
  simetrik depolama, yönlü endpoint maliyetleri ve versioned lazy heap `5`
  çekirdek vakasında geçti.
- **Dilim 4 tamamlandı:** signed volume, ortak yerel origin ile incremental
  patch delta, başlangıç/current volume durumu ve yerel/toplam mutlak bütçeler
  `6` çekirdek vakasında geçti; sıfıra yakın başlangıç hacmi Blender preflight'a
  eklendi.
- **Dilim 5 tamamlandı:** normal flip, minimum açı, bbox oranlı yüzey mesafesi,
  geometrik normal sapması, adaptif barycentric grid ve değişmeyen Blender BVH
  referansı `5` çekirdek sınır vakası ile `7` Blender BVH/adversarial vakasında
  geçti.
- **Dilim 6 tamamlandı:** kapı sıralı ana döngü, kabul sonrası atomik çalışma
  durumu güncellemesi, compact çıktı ve `SimplifyReport` hedef/kalite durma
  ayrımı `5` çekirdek vakası ile `1` gerçek Blender BVH entegrasyon vakasında
  geçti.
- **Dilim 7 uygulandı:** Blender kayıt/etkinleştirme, N-panel, temel/gelişmiş
  ayarlar, tek-commit operatörü, kalite-durması uyarısı ve panel/console raporu
  hazır. `6` background operatör vakası ve izole dizinde gerçek ZIP
  install/enable vakası geçti.
- **Kalan kabul kapısı:**
  [`MANUAL-ACCEPTANCE.md`](MANUAL-ACCEPTANCE.md) içindeki foreground UI + tek
  Undo harness'ını çalıştır.

Gerçek test komutları:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\run_blender_tests.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_core_topology.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_core_qem.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_core_volume.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_core_gates.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_blender_geometry.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_core_simplify.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_blender_simplify.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\tests\test_addon_operator.py
```

Kurulum paketi ve foreground Undo kabulü için
[`MANUAL-ACCEPTANCE.md`](MANUAL-ACCEPTANCE.md) kullanılır.

## 1. v0.1 ürün sözleşmesi

v0.1, temiz ve desteklenen tek bir aktif mesh'i yerinde sadeleştirir. Kullanıcı
hedef triangle oranı ile kalite eşiklerini verir. Çekirdek yalnız bütün kabul
kapılarından geçen yönlü half-edge collapse işlemlerini uygular.

Hedef oran bir talep, kalite eşikleri sınırdır. Hedefe eşikler içinde
ulaşılamaması hata sayılmaz; operatör erişilen sonucu ve durma nedenini raporlar.

### Desteklenen davranış

- Endpoint koruyan half-edge collapse.
- Yönlü QEM öncelik kuyruğu.
- Manifoldluk için link condition.
- Kapalı/watertight mesh preflight doğrulaması.
- Yerel ve toplam mutlak hacim sapması.
- Örneklemeli yüzey mesafesi ve geometrik normal açısı.
- Transactional yerinde commit ve tek Blender Undo adımı.
- Yalnız kapalı/watertight mesh.

### v0.1 kapsam dışı

- UV, çoklu materyal, shape key, vertex group ve özel attribute taşıma.
- Delikli veya başka biçimde açık mesh optimizasyonu.
- Boundary sadeleştirme veya sanal kapatma.
- Full-edge optimal placement veya yeni vertex üretimi.
- Sürekli Hausdorff ve global self-intersection garantisi.
- LOD zinciri ve batch işlem.
- Native/C++/Rust çekirdek.

## 2. Belgelenmiş arayüzler

### 2.1 Çekirdek seçenekleri

```python
@dataclass(frozen=True)
class SimplifyOptions:
    target_ratio: float
    max_local_volume_drift: float
    max_total_volume_drift: float
    max_surface_distance_ratio: float
    max_normal_deviation_deg: float
    min_triangle_angle_deg: float = 5.0
```

Doğrulama:

- `0 < target_ratio <= 1`
- Hacim ve mesafe oranlarında `0 <= value <= 1`
- `0 <= max_normal_deviation_deg <= 180`
- `0 < min_triangle_angle_deg <= 60`

Yerel ve toplam hacim eşikleri bağımsızdır. Yerel eşik tek bir collapse'ın
büyüklüğünü, toplam eşik başlangıca göre biriken net sapmayı sınırlar; bu nedenle
birinin diğerinden küçük olması zorunlu değildir.

Faz 0'da dondurulan ürün başlangıç değerleri: `target_ratio=0.50`,
`max_local_volume_drift=0.005`, `max_total_volume_drift=0.01`,
`max_surface_distance_ratio=0.01`, `max_normal_deviation_deg=25` ve
`min_triangle_angle_deg=5`. Gerekçeler `results/phase0b-decisions.md` içindedir.

### 2.2 Referans yüzey

```python
class ReferenceSurface(Protocol):
    def nearest(self, points: NDArrayFloat64) -> NearestResult: ...
```

`NearestResult`, her nokta için mesafe ve orijinal triangle'ın geometrik
normalini taşır. Çekirdek Blender BVH tiplerini bilmez.

### 2.3 Sonuç raporu

```python
@dataclass
class SimplifyReport:
    initial_triangles: int
    final_triangles: int
    requested_ratio: float
    achieved_ratio: float
    accepted_collapses: int
    rejected_by_reason: dict[str, int]
    final_volume_drift: float
    stop_reason: Literal["target_reached", "quality_budget_exhausted"]
    warnings: list[str]
```

Rapor UI'da özetlenir ve Blender console/log için yapılandırılmış biçimde
yazılabilir olmalıdır.

## 3. Dikey uygulama dilimleri

Her dilim kendi testleri geçmeden bir sonrakine başlanmaz.

### Dilim 1 — Preflight, snapshot ve transaction — **Tamamlandı**

Uygulanacak davranış:

- Object Mode ve tek aktif mesh kontrolü.
- Scale, modifier, triangulation, manifold, materyal ve unsupported attribute
  kontrolleri.
- Her edge'in iki triangle'a komşu olduğunu doğrulayan kapalı/watertight kontrolü;
  boundary bulunursa `open_mesh_unsupported` preflight sonucu.
- Orijinal vertex/triangle snapshot'ı.
- Çalışma dizileri ve commit sınırı.
- Paylaşılan mesh data için commit anında single-user kopya.
- Exception/iptalde sıfır Blender data değişikliği.
- Başarıda tek Undo adımı.

Bitti sayılma şartı:

- Desteklenmeyen her girdi ayrı, kullanıcıya eylem söyleyen hata üretir.
- Transaction testleri başarı, exception, iptal ve shared-data vakalarında geçer.

### Dilim 2 — Topoloji çekirdeği ve tek collapse — **Tamamlandı**

Uygulanacak davranış:

- `v_tris`, `v_neighbors`, canlılık maskeleri ve edge komşuluğu.
- Yönlü `source -> target` collapse simülasyonu.
- Link condition.
- Duplicate, degenerate ve winding kontrolleri.
- Kabul edilen collapse'ın çalışma topolojisine uygulanması.

Bitti sayılma şartı:

- Tetrahedron, cube ve link-condition karşı örnekleri Blender açmadan test edilir.
- Her kabulden sonra adjacency karşılıklı tutarlı ve manifold invariantları
  geçerlidir.

### Dilim 3 — Yönlü QEM ve lazy heap

Uygulanacak davranış:

- Triangle plane quadrics.
- Vertex başına 10 elemanlı simetrik quadric depolama.
- Her edge için iki endpoint yönünün ayrı maliyeti.
- `(cost, source, target, version)` heap kaydı.
- Collapse sonrası one-ring maliyet ve sürüm yenilemesi.
- Değişen çevrede daha önce reddedilmiş adayların yeni sürümle tekrar eklenmesi.

Bitti sayılma şartı:

- Analitik düzlem/köşe örneklerinde QEM maliyet sırası beklenen yöndedir.
- Stale kayıtlar uygulanmaz.
- Aynı girdi ve seçenekler deterministik collapse sırası üretir.

### Dilim 4 — Kapalı mesh hacim kapıları

Uygulanacak davranış:

- Kapalı başlangıç mesh'inin signed volume hesabı.
- Başlangıç/current closed volume durumu.
- Yerel ve toplam mutlak hacim eşikleri.
- Patch hesabında ortak yerel orijin ve float64.

Bitti sayılma şartı:

- Incremental hacim, tam kapalı mesh yeniden hesabıyla Faz 0 toleransında
  eşleşir.
- Pozitif/negatif farklar ve iki eşik sınır vakaları geçer.
- Sıfıra yakın başlangıç hacmi mesh'i değiştirmeden preflight hatasıdır.
- Açık mesh bu dilime ulaşmaz; preflight sırasında reddedilir.

### Dilim 5 — Geometrik kalite kapıları

Uygulanacak davranış:

- Normal flip.
- Faz 0'da dondurulmuş minimum triangle angle politikası.
- Değişmeyen orijinal mesh için tek BVH.
- Faz 0A'da seçilen örnekleme düzeni.
- BBox diagonal oranından gerçek mesafe eşiğine dönüşüm.
- Geometrik triangle normal açısı.
- Kapı başına ayrı ret kodu.

Bitti sayılma şartı:

- Her kapı için tam eşik, eşiğin hemen altı ve hemen üstü test edilir.
- Adversarial Faz 0A örnekleri regression test olur.
- Test ve kullanıcı metninde sürekli Hausdorff ya da self-intersection garantisi
  verilmez.

### Dilim 6 — Ana simplifier ve durma davranışı

Uygulanacak davranış:

- Yönlü heap'ten ucuz aday seçimi.
- Kapıların mimari belgede tanımlanan sırada kısa devre çalışması.
- Her aday için tam mesh kopyası yerine yalnız değişen yüzleri taşıyan yerel
  `CollapseDelta`; kabulde triangle maskesi, adjacency ve edge index'inin
  artımlı güncellenmesi.
- Kabul sonrası topoloji, volume state, quadric ve one-ring heap güncellemesi.
- `target_reached` ve `quality_budget_exhausted` ayrımı.
- Compact sonuç ve `SimplifyReport` üretimi.

Bitti sayılma şartı:

- Hedef oran erişilebilen ve erişilemeyen vakalar doğru durma nedeni üretir.
- Aynı seed'siz deterministik girdide byte seviyesinde eşdeğer triangle indeks
  sonucu elde edilir.
- Hiçbir ret current volume veya topolojiyi değiştirmez.
- Collapse başına `tris`/`t_alive` tam kopyası veya global edge-map taraması
  yapılmaz.

### Dilim 7 — Blender operatörü, panel ve raporlama

Temel panel:

- Target Ratio
- Max Total Volume Drift

Varsayılan kapalı “Advanced” bölümü:

- Max Local Volume Drift
- Max Surface Distance (% BBox Diagonal)
- Max Normal Deviation (Degrees)

Operatör davranışı:

- Çalıştırmadan önce değerleri doğrular.
- Preflight sorunlarını tek mesaj yığını yerine eyleme dönük ana hatayla gösterir;
  ayrıntılar logda bulunur.
- Başarıda aktif mesh'i tek commit ile değiştirir.
- Hedefe ulaşılamaması durumunda başarıyla tamamlanır fakat uyarı ve erişilen
  oranı gösterir.
- Raporu panelde ve console'da erişilebilir tutar.

Bitti sayılma şartı:

- Blender 5.0.1 temiz başlangıçta eklenti kurulup etkinleştirilebilir.
- Desteklenen mesh üzerinde çalışır ve Undo tek adımda geri döner.
- Unsupported input, exception ve kullanıcı iptali yarım mesh bırakmaz.

## 4. Test stratejisi

### 4.1 Blender'sız birim testleri

- Signed volume ve yerel-origin değişmezliği.
- Link condition doğru/yanlış vakaları.
- Yönlü endpoint QEM maliyeti.
- Lazy heap version davranışı.
- Duplicate/degenerate/winding reddi.
- Normal flip ve triangle angle sınırları.
- Yerel/toplam hacim bütçesi sınırları.
- `SimplifyReport` sayımları ve durma nedenleri.

### 4.2 Blender background entegrasyon testleri

- Preflight hata mesajları.
- `foreach_get`/çalışma dizisi dönüşümü.
- BVH nearest adaptörü.
- Başarı commit'i ve shared mesh data.
- Faz 0 test modellerinin tamamı.

Canonical test komutu:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup `
  --python .\tests\run_blender_tests.py
```

Tek-adımlı Undo ve panel etkileşimi background koşudan ayrı, interaktif Blender
kabul testiyle doğrulanır.

### 4.3 Zorunlu senaryolar

- Kapalı sphere ve cube.
- Deliği olan kutu ve açık düzlem için `open_mesh_unsupported` reddi.
- Sıfır/sıfıra yakın kapalı hacim reddi.
- Link condition ihlali.
- Pozitif ve negatif volume delta.
- Yerel eşiği geçen fakat toplam bütçeyi aşan aday.
- Bütçe nedeniyle hedef orana ulaşamama.
- Hesap sırasında exception ve eksiksiz rollback.
- Birden fazla obje tarafından paylaşılan mesh data.

### 4.4 Baseline karşılaştırması

Faz 1 sonucu, Faz 0B runner'ına yeni yöntem olarak eklenir. Aynı hedef oranlar ve
aynı örnekleme protokolü kullanılır.

Kalite bütçesi nedeniyle farklı triangle sayısında duran sonuç için Blender
Collapse baseline ayrıca gerçekleşen `achieved_ratio` ile çalıştırılır. Böylece
kalite karşılaştırması aynı triangle sayısına mümkün olduğunca yakın yapılır.

“Decimate'ten iyi” ifadesi tek bir metrik veya modelden çıkarılmaz. Fwd/bwd
örneklemeli mesafe, normal dağılımı, triangle kalitesi, hacim, runtime ve bellek
birlikte raporlanır.

## 5. v0.1 kabul kapısı

v0.1 aşağıdaki koşullar birlikte sağlanınca tamamlanmış sayılır:

1. Bütün birim ve Blender background testleri geçer.
2. Desteklenen Faz 0 model setinin tamamı çökmeden işlenir.
3. Desteklenmeyen girdiler mesh'i değiştirmeden açıklayıcı hata verir.
4. Yerel ve toplam hacim sınırları tanımlanan sayısal tolerans içinde korunur.
5. Örneklemeli mesafe ve normal kapıları regression testlerinde eşikleri aşmaz.
6. Hedefe erişilemeyen vaka doğru oranı ve `quality_budget_exhausted` durumunu
   raporlar.
7. Exception, iptal ve Undo başlangıç mesh'ini geri getirir.
8. `results/phase1.csv`, `results/phase1.json` ve okunabilir özet üretilir.
9. Performans ve kalite hakkındaki her ürün ifadesi sonuç dosyasındaki ölçüme
   bağlanır.

## 6. Paketleme ve lisans notu

Paketleme Faz 5 kapsamıdır. Blender extension biçimi güncel
`blender_manifest.toml` sözleşmesine göre ele alınacaktır. Lisans metni hukuki
tavsiye olarak yazılmayacak; dağıtım öncesinde kullanılan Python ve olası native
bağımlılıkların lisans uyumluluğu yeniden kontrol edilecektir.

Başlangıç kaynağı:
[Blender — How to Create Extensions](https://docs.blender.org/manual/en/4.3/advanced/extensions/getting_started.html).

## 7. Üretim öncesi açık-mesh inceleme kapısı

v0.1 tamamlandıktan sonra, üretim teslimi ve genel dağıtım kararı verilmeden önce
delikli ve diğer açık mesh'ler için ayrı bir tasarım incelemesi yapılır.

İnceleme en az şu seçenekleri karşılaştırır:

- Açık mesh'i ürün kapsamında tutmayıp açık preflight hatasını sürdürmek.
- Boundary'yi sabit tutan ayrı bir açık-mesh optimizasyon modu.
- Sanal kapatma veya farklı bir normalize hata metriği.
- Kullanıcıdan kapatma/onarım isteyen bir hazırlık iş akışı.

İnceleme sonucu destek kararı verilirse yeni kapsam, metrik sözleşmesi, test seti
ve maliyet tahmini ayrı bir planla onaylanmadan mevcut kapalı-mesh çekirdeğine
eklenmez. Destek verilmeyecekse bu sınırlama ürün dokümantasyonunda görünür
kalır.

## 8. Faz 1 sırasında belge disiplini

- Her dilim tamamlandığında bu belgede durum ve gerçek test komutu güncellenir.
- Hipotezler ölçüm sonucu olmadan “doğrulandı” statüsüne geçirilmez.
- Eşik veya formül değişirse `ARCHITECTURE.md`, testler ve panel sözleşmesi aynı
  değişiklikte güncellenir.
- Yeni kapsam eklemek yerine v0.1 dışı fikirler ileri faz bölümüne yazılır.
