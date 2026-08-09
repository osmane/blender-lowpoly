# HANDOFF — Blender Low-Poly Mesh Optimizasyon Eklentisi

> Bu belge yeni bir mühendis veya yeni bir AI oturumu için operasyonel başlangıç
> noktasıdır. Teknik gerekçeler ve uygulama ayrıntıları bağlantılı belgelerde
> tutulur.
>
> Son güncelleme: 2026-08-10

## 1. Güncel durum

| Alan | Durum |
|---|---|
| Proje | **Faz 0 tamamlandı; Faz 1 Dilim 1–5 tamamlandı** |
| Uygulama kodu | **Preflight/transaction, topoloji, yönlü QEM/lazy heap, hacim ve geometrik kalite kapıları ile Blender BVH referansı var; ana simplifier/UI henüz yok** |
| Otomatik test | **Faz 0, full baseline validator ve Faz 1 Dilim 1–5 testleri geçti** |
| Benchmark sonucu | **Faz 0B full Blender Decimate baseline var** |
| Git deposu/geçmişi | **Var; Dilim 4 commit `7e6e668`, Dilim 5 çalışma ağacında** |
| Blender ortamı | **Doğrulandı** |
| Mimari kararlar | Aşağıdaki v0.1 kararları kabul edildi |

**Doğrulandı:** `spike/` altındaki Faz 0A kodu Blender 5.0.1 background
oturumunda çalıştı; foreground UI operatörü tek Undo ile geometriyi ve shared
mesh-data bağlantısını geri yükledi. Sonuçlar `results/phase0a/` altındadır.
Bunlar ürün özelliği veya benchmark sonucu değildir.

## 2. Hedef

Var olan üçgenlenmiş bir Blender mesh'ini endpoint koruyan half-edge collapse
işlemleriyle sadeleştiren ve her adayı kullanıcı tarafından belirlenen kalite
sınırlarına göre kabul veya reddeden bir Blender eklentisi geliştirmek.

Araç hedef üçgen oranına ulaşmaya çalışır. Kalite bütçeleri daha fazla collapse'a
izin vermiyorsa erken durur; bu durum hata değildir. Ulaşılan oran ve durma nedeni
kullanıcıya raporlanır.

### Kapsam dışı

- Quad retopoloji ve animasyona hazır topoloji üretmek.
- Girdi modelini sanatsal olarak düzeltmek veya güzelleştirmek.
- v0.1'de UV, shape key, vertex group, özel normal veya çoklu materyal taşımak.
- v0.1'de delikli veya başka biçimde kapalı olmayan mesh'leri optimize etmek.
- v0.1'de self-intersection bulunmadığını matematiksel olarak kanıtlamak.
- v0.1'de gerçek, sürekli Hausdorff mesafesi garantisi vermek.
- Faz 0A sırasında ürün paneli, tam simplifier veya benchmark üretmek.

## 3. Kaynaklar ve belge haritası

Tarihsel girdiler değiştirilmeden korunur:

- [`mesh_optimizasyon_oturum_soru_cevap.txt`](mesh_optimizasyon_oturum_soru_cevap.txt)
- [`notes.txt`](notes.txt)

Devam belgeleri:

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — algoritma, veri akışı,
  topoloji ve kalite sözleşmesi.
- [`docs/PHASE0-VALIDATION-PLAN.md`](docs/PHASE0-VALIDATION-PLAN.md) — minimal
  spike, metrikler ve Blender baseline protokolü.
- [`docs/PHASE1-IMPLEMENTATION-PLAN.md`](docs/PHASE1-IMPLEMENTATION-PLAN.md) —
  dikey uygulama dilimleri, arayüz ve kabul testleri.

Statü terimleri:

- **Doğrulandı:** Mevcut ortamda komut veya API ile kontrol edildi.
- **Kabul edilmiş karar:** v0.1 kapsamında uygulanacak seçim.
- **Hipotez:** Ölçülmeden doğru kabul edilmeyecek beklenti.
- **Bilinen sınırlama:** v0.1'in özellikle çözmediği durum.
- **Açık araştırma:** Sonucu Faz 0 deneyleriyle belirlenecek konu.

## 4. Doğrulanmış ortam

| Bileşen | Değer |
|---|---|
| Blender | 5.0.1 |
| Blender yolu | `C:\Program Files\Blender Foundation\Blender 5.0\blender.exe` |
| Blender Python | 3.11.13 |
| Blender NumPy | 1.26.4 |
| Proje dizini | `G:\MyProject-G\blender-lowpoly` |

PowerShell doğrulama komutu:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup `
  --python-expr "import bpy,sys,numpy; print(bpy.app.version_string, sys.version.split()[0], numpy.__version__)"
```

Bu komut kullanıcı ayarlarından bağımsız, arka planda çalışan temiz bir Blender
oturumu açar.

## 5. Kabul edilmiş v0.1 kararları

1. Temel işlem endpoint koruyan **half-edge collapse** olacaktır. Yeni vertex
   konumu üretilmez; kaynak vertex hedef endpoint'e çöker.
2. Adaylar **yönlü QEM maliyeti** ile sıralanır. Kuyruk kaydı
   `(cost, source, target, version)` biçimindedir.
3. Collapse öncesinde **link condition** ve diğer topolojik kontroller çalışır.
4. v0.1 yalnız kapalı/watertight mesh kabul eder. Herhangi bir boundary edge
   bulunan girdi optimizasyon başlamadan reddedilir.
   Gerekçe: Açık mesh hacmi, boundary politikası ve olası sanal kapatma ayrı bir
   algoritma/test maliyeti oluşturur; bu maliyet v0.1 için kabul edilmemiştir.
5. Orijinal yüzey işlem boyunca değişmeyen referans snapshot olarak tutulur.
6. Çekirdek `bpy` bağımsız olur; Blender erişimi yalnız `addon/` katmanında
   bulunur.
7. CGAL v0.1 bağımlılığı değildir. Önce Python/NumPy çekirdeği ölçülecektir.
8. Aktif obje yerinde değiştirilir, fakat yalnız başarı sonunda tek commit
   yapılır ve işlem tek Blender Undo adımıdır.
9. Paylaşılan mesh data commit öncesinde aktif obje için single-user yapılır;
   diğer objeler değiştirilmez.
10. Hacim koruması yerel ve toplam olmak üzere iki ayrı mutlak sapma eşiği
    kullanır. Hem küçülme hem büyüme sınırlandırılır.

## 6. v0.1 girdi ve çıktı sözleşmesi

### Desteklenen girdi

- Object Mode'da tek aktif `MESH` obje.
- Uygulanmış scale: `(1, 1, 1)`.
- Modifier stack boş.
- Tamamen üçgenlenmiş, tutarlı yönlendirilmiş, kapalı/watertight 2-manifold
  yüzey; boundary edge bulunmamalıdır.
- Tek materyal.
- UV layer, shape key, vertex group ve korunması gereken özel mesh attribute'u
  yok.

Delikli veya başka biçimde açık mesh, aktif mesh değiştirilmeden açıklayıcı
`open_mesh_unsupported` preflight hatasıyla reddedilir. Bu mesh'ler için sanal
cap, boundary koruma veya başka bir optimizasyon yolu v0.1'de uygulanmaz.

### Çıktı

- Aktif objenin mesh'i optimize edilmiş üçgen mesh ile değiştirilir.
- Obje adı ve transformu korunur.
- İşlem başarılı olmazsa başlangıç mesh'i değişmeden kalır.
- Kullanıcı sonucu tek Undo işlemiyle geri alabilir.

## 7. Kalite sözleşmesi

Preflight kapalı/watertight mesh şartını doğruladıktan sonra v0.1 her yönlü
collapse adayını şu sırayla değerlendirir:

1. Güncellik ve link-condition/topoloji.
2. Korunmuş özellikler.
3. Duplicate/degenerate triangle ve winding.
4. Normal flip.
5. Minimum üçgen açısı.
6. Yerel hacim sapması.
7. Toplam hacim bütçesi.
8. Örneklemeli yüzey mesafesi ve geometrik normal sapması.

**Bilinen sınırlama:** Son kapı orijinal yüzeye karşı örneklemeli bir kontroldür.
Bu nedenle “ölçülen örnekler tanımlı eşiği aşmadı” anlamına gelir; sürekli
Hausdorff sınırı veya self-intersection bulunmadığı anlamına gelmez.

Hacim, kapalı başlangıç yüzeyinin mutlak signed volume değerine göre normalize
edilir. Başlangıç hacmi sayısal olarak anlamsız düzeyde küçükse işlem başlamaz.
Ayrıntılı formüller mimari belgededir.

## 8. Belgelenmiş kullanıcı ayarları

Temel panel:

- `target_ratio = 0.50`
- `max_total_volume_drift = 0.01`

Gelişmiş panel:

- `max_local_volume_drift = 0.005`
- `max_surface_distance_ratio = 0.01`
- `max_normal_deviation_deg = 25`

İç güvenlik değeri `min_triangle_angle_deg = 5` olarak dondurulmuştur. Karar
gerekçeleri `results/phase0b-decisions.md` içindedir.

Sonuç raporu en az şu alanları içerir:

- Başlangıç ve sonuç üçgen sayısı.
- İstenen ve ulaşılan oran.
- Kabul edilen collapse sayısı.
- Kapı başına ret sayısı.
- Son toplam hacim sapması.
- Uyarılar ve durma nedeni.

Kalite kapıları nedeniyle hedefe ulaşılamadığında durma nedeni
`quality_budget_exhausted` olur.

## 9. Araştırma ve sonraki fazlar

- **Faz 0A ölçümü:** Adaptif barycentric grid bilinen adversarial ihlallerde
  sıfır kaçırma sağladı; Faz 0B maliyet ölçümü tamamlanmadan ürün varsayılanı
  olarak dondurulmayacak.
- **Hipotez:** Hacim kapısı, mesafe ve normal kapılarının yakalamadığı yararlı
  vakaları yakalayabilir. Ablation ölçümü yapılmadan ürün iddiası olmayacak.
- **Faz 2 araştırması:** Normal konisi, UV/material/sharp sınırları ve ağırlıklı
  özellik koruması. Normal konisinin tek başına crease koruduğu varsayılmayacak.
- **Faz 3 yönü:** Ortak orijinal vertex buffer ile farklı LOD index buffer'ları.
  Bu yol Blender'a ayrı compact mesh üretme yolundan ayrıdır.
- **Faz 4:** Yalnız profil sonucu gerekirse native çekirdek veya meshoptimizer.
- **Faz 5:** Paketleme, dağıtım ve güncel lisans incelemesi.
- **Üretim öncesi zorunlu inceleme:** Delikli ve diğer açık mesh'lerin nasıl
  optimize edileceği yeniden değerlendirilecek. Bu inceleme; destek ekleme,
  ayrı bir çalışma modu geliştirme veya kapsam dışı durumunu ürün sözleşmesinde
  açıkça sürdürme kararlarından biriyle sonuçlanmalıdır.

## 10. Devam sırası

1. ~~Yukarıdaki PowerShell komutuyla ortamı yeniden doğrula.~~ **Tamamlandı.**
2. ~~[`docs/PHASE0-VALIDATION-PLAN.md`](docs/PHASE0-VALIDATION-PLAN.md)
   içindeki **Faz 0A minimal spike** çalışmasını tamamla.~~ **Tamamlandı.**
3. ~~**Faz 0B baseline harness** çalışmasını uygula.~~ **Tamamlandı.**
4. ~~Sonuçları kaydet ve açık örnekleme/default kararlarını dondur.~~
   **Tamamlandı.**
5. [`docs/PHASE1-IMPLEMENTATION-PLAN.md`](docs/PHASE1-IMPLEMENTATION-PLAN.md)
   içindeki dikey dilimleri sırayla uygula. **Dilim 1–5 tamamlandı; sıradaki
   Dilim 6 ana simplifier ve durma davranışı.**

Bu sıra değiştirilecekse gerekçe ve yeni karar önce belgelerde güncellenmelidir.

Faz 0A otomatik koşusu:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\spike\run_phase0a.py -- `
  --output .\results\phase0a
```

Foreground Undo kabulü kullanıcı etkileşimi gerektirir. Hazır harness:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --factory-startup --python .\spike\undo_acceptance.py -- `
  --manual --output .\results\phase0a\foreground-undo.json
```

Açılan mesajdaki `1. Run Transaction Probe` düğmesine bir kez tıklanır. Harness,
gerçek UI operatörü event döngüsünü tamamladıktan sonra Blender Undo operatörünü
tam bir kez çağırır; geometriyi ve paylaşılan mesh-data bağlantısını doğrulayıp
sonucu otomatik yazar. F3, sahneye tıklama veya Ctrl+Z gerekmez.
