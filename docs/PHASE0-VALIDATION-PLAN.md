# Faz 0 — Doğrulama Spike'ı ve Baseline Planı

> Statü: **Uygulama öncesi kabul edilmiş çalışma sırası**
>
> Bu faz ürün eklentisini tamamlamaz. Amaç, topolojik ve geometrik varsayımları
> küçük deneylerle sınamak ve sonraki kalite iddiaları için tekrarlanabilir bir
> baseline üretmektir.

## Uygulama durumu — 2026-08-10

Faz 0A'nın topoloji/collapse/hacim, envelope BVH ve transaction background
probe'ları Blender 5.0.1'de geçti. Foreground UI kabulünde operatör bir kez,
Blender Undo bir kez çalıştı; geometri ve shared mesh-data bağlantısı geri geldi.
Makine sonuçları `results/phase0a/` altındadır. **Faz 0A tamamlandı.**

Faz 0B full profile da tamamlandı: beş desteklenen model, iki Decimate yöntemi,
dört hedef oran ve iki beklenen preflight vakası işlendi. `40` ölçüm satırı
validator tarafından doğrulandı ve Decimate triangle sayımları ikinci koşuda
birebir tekrarlandı. Sonuçlar `results/baseline.{csv,json,md}`; dondurulan
kararlar `results/phase0b-decisions.md` içindedir. **Faz 0 tamamlandı.**

Hazır manuel kabul harness'ı:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --factory-startup --python .\spike\undo_acceptance.py -- `
  --manual --output .\results\phase0a\foreground-undo.json
```

Harness sonucu `undo_post` sonrasında kendisi doğrular; kullanıcı yalnız ekrandaki
`1. Run Transaction Probe` düğmesine tıklar. Gerçek UI operatörü tamamlandıktan
sonra harness Blender Undo operatörünü tam bir kez çağırır; klavye odağına veya
sahne tıklamasına bağlı değildir.

Gerçek koşu komutu:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python-exit-code 1 `
  --python .\spike\run_phase0a.py -- `
  --output .\results\phase0a
```

İlk ölçüm kararları:

- Adaptif barycentric grid bilinen adversarial ihlallerin sıfırını kaçırdı;
  3 köşe + centroid ve midpoint eklenen düzenlerin her biri üç ihlal kaçırdı.
- `min_triangle_angle_deg = 5` Faz 0B karşılaştırması için korunuyor.
- `1e-12 * bbox_diagonal^3` hacim epsilon'u sınır probe'unu geçti.
- Faz 0B aday karşılaştırma eşikleri yerel hacim `%0.5`, toplam hacim `%1`,
  bbox diagonal yüzey mesafesi `%1` ve normal sapması `15°` olarak kaydedildi;
  bunlar nihai ürün varsayılanları değildir.

Gezinme: [`HANDOFF.md`](../HANDOFF.md) · [`Mimari`](ARCHITECTURE.md) ·
[`Faz 1 planı`](PHASE1-IMPLEMENTATION-PLAN.md)

## 1. Faz ayrımı

- **Faz 0A:** Minimal endpoint-collapse ve metrik spike'ı.
- **Faz 0B:** Blender Decimate baseline ve ölçüm harness'ı.

Faz 0A kabul şartları tamamlanmadan Faz 0B'ye, Faz 0B sonuçları kaydedilmeden
Faz 1 ürün çekirdeğine geçilmez.

## 2. Ortam kaydı

Her koşu şu bilgileri sonuç metadata'sına yazar:

- Tarih ve saat dilimi.
- İşletim sistemi ve CPU modeli.
- Kullanılabilir RAM.
- Blender tam sürümü ve build hash'i.
- Python ve NumPy sürümü.
- Çalıştırılan tam komut.
- Test modeli veya üretim parametreleri.
- Rastgele örnekleme seed'i.
- Warm-up sayısı ve ölçülen tekrar sayısı.

PowerShell ortam doğrulaması:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup `
  --python-expr "import bpy,sys,numpy; print('BLENDER', bpy.app.version_string); print('PYTHON', sys.version.split()[0]); print('NUMPY', numpy.__version__)"
```

**Doğrulandı, 2026-08-10:** Blender 5.0.1, Python 3.11.13 ve NumPy 1.26.4.

## 3. Faz 0A — Minimal doğrulama spike'ı

### 3.1 Amaç

Tam simplifier veya UI yazmadan önce aşağıdaki sözleşmelerin uygulanabilir
olduğunu göstermek:

1. Yönlü endpoint-collapse simülasyonu.
2. Link condition ile manifoldluk koruması.
3. Açık/delikli mesh'in preflight sırasında reddi.
4. Kapalı mesh'te yerel patch signed-volume farkı.
5. İki hacim bütçesinin doğru birikmesi.
6. Değişmeyen referans yüzeye örneklemeli sorgu.
7. Hata/iptalde Blender mesh'inin değişmeden kalması.

### 3.2 Spike kapsamı

Spike yalnız prosedürel, küçük mesh'ler üzerinde tek veya birkaç elle seçilmiş
collapse çalıştırır. Öncelik kuyruğu, ürün paneli, LOD ve performans
optimizasyonu bu aşamada yoktur.

Uygulanmış çıktılar:

```text
spike/
  phase0a_common.py
  collapse_probe.py
  envelope_probe.py
  transaction_probe.py
  run_phase0a.py

results/phase0a/
  environment.json
  probe-results.json
  envelope-sampling.md
  README.md
```

### 3.3 Prosedürel vaka seti

| Vaka | Amaç |
|---|---|
| Tetrahedron | En küçük kapalı manifold ve signed volume işareti |
| Triangulated cube | Endpoint-collapse, winding ve normal flip |
| Düşük subdiv icosphere | Eğri yüzey ve yerel patch hesabı |
| Deliği olan kutu | Açık mesh preflight reddi |
| Açık düzlem | Açık mesh preflight reddi |
| Bow-tie vertex | Non-manifold preflight reddi |
| Link-condition karşı örneği | Aday bazlı topoloji reddi |
| Paylaşılan mesh data | Yalnız aktif objenin değişmesi |

Her prosedürel mesh sabit vertex/triangle dizilerinden üretilir. Blender sürümü
değiştiğinde geometri üretiminin sessizce değişmemesi için primitive operator
varsayılanlarına güvenilmez.

### 3.4 Topoloji deneyleri

Her aday için test sırası:

1. Canlı source/target ve edge komşuluğunu doğrula.
2. Link setlerini hesapla.
3. Collapse'ı çalışma kopyasında simüle et.
4. Duplicate, degenerate ve winding sonuçlarını kontrol et.
5. Kabul edilen vaka için Euler karakteristiğini ve manifoldluğu tekrar ölç.

Kabul şartı:

- Geçerli aday beklenen source vertex'i ve iki triangle'ı kaldırır.
- Karşı örnekler mesh'i değiştirmeden doğru ret kodunu üretir.
- Kabul sonrası her edge tam iki triangle'a komşudur; boundary oluşmaz.
- Boundary edge içeren herhangi bir girdi, collapse veya hacim hesabı başlamadan
  `open_mesh_unsupported` preflight sonucunu üretir.

### 3.5 Kapalı mesh hacim deneyi

Yerel patch üzerinden biriken hacim, her kabulden sonra bütün kapalı mesh'in
signed volume değerinin yeniden hesaplanmasıyla karşılaştırılır.

Kabul şartı:

- Incremental ve tam hesap float64 toleransı içinde eşleşir.
- Açık mesh için sanal cap veya yaklaşık hacim üretilmez.

Float64 karşılaştırma toleransı hem mutlak hem ölçekli kullanılır:

```text
abs_error <= 1e-12 * bbox_diagonal^3
or
relative_error <= 1e-10
```

### 3.6 Hacim bütçesi deneyleri

Her aday için:

```text
local_drift = abs(delta_volume) / abs(initial_closed_volume)
candidate_total_drift = abs(
    current_closed_volume + delta_volume - initial_closed_volume
) / abs(initial_closed_volume)
```

Zorunlu sınır testleri:

- Pozitif ve negatif `delta_volume` aynı mutlak büyüklükte aynı sonucu verir.
- Yerel eşiğe tam eşit aday kabul edilir.
- Yerel eşiği bir float toleransından fazla aşan aday reddedilir.
- Yerel eşiği geçen fakat toplam bütçeyi aşan aday reddedilir.
- Reddedilen aday `current_closed_volume` değerini değiştirmez.
- Kabul edilen aday değeri tam bir kez günceller.
- Başlangıç hacmi `1e-12 * diagonal^3` veya altındaysa işlem başlamaz.

### 3.7 Envelope örnekleme araştırması

**Açık araştırma:** v0.1 runtime kapısında kullanılacak triangle örnekleme
düzeni bu deneyle seçilir.

Karşılaştırılacak en az üç düzen:

1. Üç köşe + centroid.
2. Üç köşe + üç edge midpoint + centroid.
3. Triangle edge uzunluğu ile mesafe eşiğine göre adaptif barycentric grid.

Adversarial yüzeyler:

- İnce çıkıntı.
- Dar oluk.
- Yakın fakat ters eğimli yüzey.
- Büyük triangle altında küçük geometrik detay.
- Triangle köşeleri yakınken orta bölümün uzaklaştığı yüzey.

Her düzen için BVH sorgu sayısı, süre, kaçırılan kasıtlı ihlal ve yanlış ret sayısı
kaydedilir. Seçim kuralı:

- Önce adversarial sette sıfır bilinen ihlal kaçıran düzenler alınır.
- Bunlar arasından en az BVH sorgusu kullanan seçilir.
- Hiçbiri sıfır kaçırma sağlamazsa adaptif düzen seçilir ve kalan açıklar bilinen
  sınırlama olarak raporlanır.

Bu deney tamamlanmadan “şu kadar örnek yeterlidir” ifadesi mimari sözleşmeye
eklenmez.

### 3.8 Transaction deneyi

Aktif objeyi değiştiren deneme operatörü üç durumda sınanır:

- Başarılı commit.
- Hesap sırasında kasıtlı exception.
- Kullanıcı iptali.

Kabul şartı:

- Başarıda mesh yalnız bir kez değişir.
- Exception ve iptalde vertex/triangle dizileri ile mesh data bağlantısı başlangıç
  durumunda kalır.
- Paylaşılan data başarıda yalnız aktif obje için single-user olur.
- İnteraktif Blender kabul testinde Undo tek adımda başlangıç durumunu geri
  getirir. Background probe transaction verisini doğrular; UI Undo kabulü
  foreground oturumda yapılır.

### 3.9 Faz 0A bitiş kapısı

Faz 0A ancak şu durumda tamamlanır:

- Bütün prosedürel vakalar beklenen sonucu verir.
- Kapalı mesh hacminde incremental/tam yeniden hesaplama karşılaştırması geçer.
- Envelope örnekleme kararı ve kanıt dosyası yazılmıştır.
- `min_triangle_angle_deg` ve sayısal epsilon sonuçlara göre korunmuş veya
  gerekçeli biçimde değiştirilmiştir.
- Ürün paneli için aday varsayılan eşikler ve bunların Faz 0B'de nasıl
  karşılaştırılacağı ölçüm notuna yazılmıştır. Nihai varsayılanlar Faz 0B
  tamamlanmadan dondurulmaz.

## 4. Faz 0B — Baseline ve metrik harness'ı

### 4.1 Test modeli seti

| Model | Neyi sınar |
|---|---|
| Subdiv 5 icosphere | Kapalı, temiz, eğri yüzey |
| Bevel uygulanmış küp | Hard-surface ve keskin bölgeler |
| Prosedürel organik karakter proxy'si | Organik karma geometri; Blender 5.0.1 Suzanne boundary içerdiği için strict kapalı-mesh baseline'ında kullanılmadı |
| İnce duvarlı watertight kabuk | Küçük fakat tanımlı kapalı hacim |
| Deliği olan kutu | Desteklenmeyen açık mesh preflight sonucu |
| UV'siz statik prop | Gerçekçi oyun varlığı |
| Bilerek bozuk mesh | Preflight hata kalitesi |

Procedural olmayan her asset için kaynak, lisans, dosya hash'i ve uygulanan
hazırlık adımları kaydedilir.

### 4.2 Baseline araçları

Hedef triangle oranları:

```text
0.75, 0.50, 0.25, 0.10
```

Çalıştırılacak baseline'lar:

1. Blender Decimate — Collapse modu.
2. Blender Decimate — Planar modu.
3. İsteğe bağlı sonraki karşılaştırma: meshoptimizer.

Collapse modu doğrudan `Ratio` kullanır. Planar modu yalnız `Angle Limit`
kullandığı için aynı hedefe şu deterministik arama uygulanır:

1. `[0°, 180°]` aralığında 24 adımlı binary search çalıştır.
2. Denenen `(angle, triangle_count)` çiftlerini cache'le.
3. Sayımın beklenen monotonluğu bozulursa `0.5°` sabit grid fallback uygula.
4. Mutlak hedef triangle farkı en küçük sonucu seç.
5. Eşitlikte daha küçük angle değerini seç.

Bu fark Blender'ın resmi Decimate açıklamasıyla belgelenir:
[Blender 5.0 Decimate Modifier](https://docs.blender.org/manual/nb/5.0/modeling/modifiers/generate/decimate.html).

### 4.3 Örnekleme protokolü

Surface-distance ölçümü deterministik, yüzey alanı ağırlıklı barycentric örnekler
kullanır.

İlk ölçüm bütçesi:

```text
sample_count = min(1_000_000, max(100_000, 10 * triangle_count))
seed = 20260810
```

Örnek sayısı ve seed her sonuç satırında saklanır. Faz 0A daha güçlü bir örnekleme
şeması seçerse runner bu şemayı ve sürüm kimliğini de kaydeder.

“Hausdorff” tek başına kullanılmaz. Metrik adları:

```text
sampled_hausdorff_fwd
sampled_hausdorff_bwd
sampled_surface_distance_mean
```

### 4.4 Ölçülecek metrikler

```python
{
  "tri_count": int,
  "vert_count": int,
  "sampled_hausdorff_fwd": float,
  "sampled_hausdorff_bwd": float,
  "sampled_surface_distance_mean": float,
  "volume_drift": float,
  "normal_dev_p50": float,
  "normal_dev_p95": float,
  "normal_dev_max": float,
  "min_tri_angle": float,
  "tri_angle_p01": float,
  "render_diff": float,
  "runtime_seconds": float,
  "peak_memory_bytes": int,
  "sample_count": int,
  "seed": int,
}
```

Açık mesh baseline geometrik kalite metrikleri üretmeye geçirilmez; preflight
sonucu `open_mesh_unsupported` olarak ayrı kaydedilir.

### 4.5 Render karşılaştırması

Turntable karşılaştırması sekiz sabit yönden yapılır. Aşağıdakiler metadata ile
sabitlenir:

- Kamera projeksiyonu, uzaklığı ve lensi.
- Obje framing yöntemi.
- Render motoru ve sample sayısı.
- Işıklar ve world rengi.
- Çözünürlük.
- Color management/view transform.
- Arka plan ve alpha davranışı.

Render farkı tek başına kalite kararı değildir; geometrik metriklerin yanında
tanılama sağlar.

### 4.6 Çalıştırma sözleşmesi

Canonical PowerShell biçimi:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup `
  --python .\metrics\run_baseline.py -- `
  --output .\results\baseline.csv
```

Runner aynı koşuda makine tarafından okunabilir CSV/JSON ve insan tarafından
okunabilir Markdown özet üretir:

```text
results/baseline.csv
results/baseline.json
results/baseline.md
results/environment.json
```

### 4.7 Faz 0B bitiş kapısı

- Bütün desteklenen test modelleri tek komutla işlenir.
- Desteklenmeyen model beklenen preflight sonucuyla raporlanır; koşu çökmez.
- Collapse ve Planar baseline prosedürleri deterministiktir.
- Fwd/bwd örneklemeli mesafeler, normal, triangle quality, runtime ve bellek
  metrikleri sonuçlarda bulunur.
- Hacim metriği yalnız kapalı/watertight desteklenen vakalarda sayı üretir.
- Performans ve kalite iddiaları sonuç dosyasındaki ölçümlere bağlanır.

## 5. Faz 1'e devir

Faz 0 sonunda aşağıdaki kararlar sonuç dosyasına dayanarak dondurulur:

- Runtime envelope örnekleme düzeni.
- İlk panel varsayılanları.
- Kapalı hacim için sayısal epsilon.
- Minimum triangle angle politikası.
- Faz 1 için gerçekçi triangle sayısı ve süre hedefi.

Bu değerler dondurulmadan Faz 1 UI implementasyonu başlamaz.
