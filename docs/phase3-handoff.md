# Phase 3 Handoff — Refactor Blender Mesh Simplification Method

> Aktif geliştirme dalı: `phase3-vertex-removal`
>
> Zorunlu taban commit: `d815812bb074e10bf64a88ac52cc061c97703fa3`
>
> Durum: Phase 3 dalı doğrudan bu commit'ten oluşturuldu. Bu belge
> `dd9bee3a619f8305cca4390199107120ff36036d` içinden ayrıca taşındı; o
> commit'teki başarısız Regional Surface uygulama kodu Phase 3 dalına alınmadı.

## Geliştirme tabanı ve dal sözleşmesi

Sonraki geliştirmeler `phase3-vertex-removal` dalında ve
`d815812bb074e10bf64a88ac52cc061c97703fa3` commit'inin soyunda yapılmalıdır.
`main` dalındaki `dd9bee3` başarısız alan-yöntemi deneyi tarihsel kayıt olarak
kalır; Phase 3 için kod tabanı değildir.

Bu dalda aktif görev için kanonik belge bu dosyadır. Kök dizindeki
`HANDOFF.md`, `d815812` anındaki iki aşamalı Volume Limit uygulamasının tarihsel
durumunu anlatır; iki belge çelişirse Phase 3 geliştirmesinde bu dosya geçerlidir.

Taban commit'ten korunup yeniden kullanılacak altyapı:

* artımlı topology/adjacency ve kararlı face-slot kimlikleri,
* deterministik QEM candidate sırası,
* lokal candidate refresh frontier'i, stale-record güvenliği ve heap
  compaction,
* signed-volume, lokal patch-volume ve tam mesh-volume hesapları,
* normal/orientation, triangle quality ve örneklemeli yüzey kapıları,
* preflight, transaction, tek commit/Undo ve Blender operatör/UI iskeleti,
* mevcut test ve diagnostics altyapısı.

`d815812` içindeki aşağıdaki davranışlar kabul edilmiş Phase 3 davranışı
değildir ve aynen sürdürülmemelidir:

* yönlü endpoint-preserving edge collapse simplification primitive'i,
* `priority` ve `total` adlı iki aşamalı Volume Limit karar akışı,
* kabul edilen bölgeyi sonraki bütün aşamalar için kalıcı kilitleyen politika,
* global volume tolerance'ı candidate başına uygulayan karar,
* Phase A/Phase B geçişini Phase 3 pass sistemi gibi yorumlamak.

Phase 3'te candidate başına signed-volume farkı yalnız lokal değerlendirme ve
triangulation seçimi için kullanılmalıdır. UI'daki global volume tolerance,
tamamlanmış pass sonunda orijinal hacme göre yapılan tam hesapta uygulanmalı;
limit aşılırsa pass başlangıcı checkpoint'ine rollback yapılmalıdır.

Her Phase 3 uygulama commit'i bu taban sözleşmesini korumalıdır. `dd9bee3`
veya başka bir başarısız deneyden kod alınması gerekirse bütün commit merge ya
da cherry-pick edilmemeli; gerekli parça diff üzerinden tek tek incelenip Phase
3 testleriyle yeniden doğrulanmalıdır.

## İlk uygulama sınırı

İlk kod değişikliği aşağıdaki dikey dilimi hedeflemelidir:

1. Bir vertex one-ring'ini ve cavity sınırını mutasyon yapmadan çıkar.
2. Cavity için sınırlı ve deterministik triangulation seçenekleri üret.
3. Topology, orientation, quality ve lokal signed-volume kapılarıyla en iyi
   geçerli patch'i seç.
4. Patch'i artımlı uygula, yeni triangle'ları güncel pass kimliğiyle işaretle
   ve yalnız etkilenen candidate çevresini yenile.
5. Pass başlangıcında checkpoint al; pass sonunda tam hacmi yeniden hesaplayıp
   kabul et veya rollback yap.
6. Edge-collapse yolunun kaldırıldığını ve yeni primitive'in deterministik,
   transaction-safe ve rollback-safe olduğunu otomatik testlerle kanıtla.

## Amaç

Mevcut **edge collapse** yaklaşımını kaldır ve bunun yerine:

**vertex removal + one-ring cavity retriangulation**

kullan.

Bir vertex kaldırıldığında, ona bağlı üçgenlerin oluşturduğu boşluk yeni vertex eklenmeden mevcut sınır vertex'leri kullanılarak triangulate edilmelidir.

Half-edge/BMesh altyapısını kaldırmak gerekmez; yalnızca simplification primitive değişmelidir.

## Candidate değerlendirmesi

Bir vertex'i gerçekten silmeden önce işlemi değerlendir:

* one-ring/topology geçerli mi?
* cavity düzgün triangulate edilebiliyor mu?
* mevcut validity kontrollerinden geçiyor mu?
* volume error izin verilen değerde mi?
* triangle quality kriterleri sağlanıyor mu?

Geçerli triangulation seçenekleri arasında hacim değişimini düşük tutan, geometrik olarak sağlıklı sonucu seç.

Hacim farkını tüm mesh'i yeniden hesaplayarak değil, silinen star ile oluşturulacak patch arasındaki signed-volume farkından lokal olarak hesapla.

## Aynı pass içinde lokal zincirleme simplification'ı engelle

Vertex removal ile oluşturulan yeni triangle'ları o simplification pass'ine ait olarak işaretle.

Bir candidate vertex'in bağlı triangle'ları arasında **mevcut pass sırasında oluşturulmuş bir triangle varsa**, o vertex'i o pass için atla.

Yeni pass başladığında önceki pass'te oluşturulan triangle'lar tekrar normal/dokunulmamış kabul edilsin.

Amaç, algoritmanın aynı lokal bölgede art arda removal yaparak yoğunlaşmasını engellemek ve simplification'ı mesh üzerinde daha dengeli dağıtmaktır.

## Pass sistemi

Simplification birden fazla pass halinde çalışsın.

Her pass:

1. Uygun vertex removalları yapar.
2. Aynı pass'te oluşturulan patch'lerin çevresini korur.
3. Candidate kalmadığında veya pass doğal olarak tamamlandığında durur.
4. Pass sonunda mesh hacmini tam olarak yeniden hesaplar.

Başlangıç mesh hacmini `V_original` olarak sakla.

Global volume error her zaman **orijinal mesh'e göre** hesaplanmalı.

## Global volume tolerance

Global volume tolerance'ı her vertex işleminde uygulama.

Yalnızca tamamlanmış pass sonunda kontrol et.

Eğer tamamlanan pass sonucunda:

```text
abs(V_current - V_original) / abs(V_original)
```

UI'daki global tolerance değerini aşıyorsa, o pass'in değişikliklerini geri al ve önceki kabul edilmiş mesh durumunda dur.

Bu nedenle pass başlangıcında güvenilir bir checkpoint/rollback mekanizması kullan.

## Mevcut kriterleri koru

Eklentide halihazırda bulunan ve faydalı olan kontrolleri mümkün olduğunca yeniden kullan:

* topology/manifold validity
* triangle quality
* normal/orientation kontrolleri
* geometric error
* self-intersection kontrolleri varsa bunlar
* mevcut UI ve stopping conditions

Çalışan sistemi gereksiz yere yeniden yazma.

## Performans

Özellikle şu noktalarda gereksiz pahalı global işlemlerden kaçın:

* Her removal sonrası tüm candidate'ları yeniden hesaplama; yalnızca etkilenen lokal çevreyi güncelle.
* Candidate queue varsa kullanmaya devam et ve stale candidate'ları güvenli şekilde yönet.
* Her candidate için tüm mesh hacmini hesaplama.
* Çok yüksek valence vertex'lerde tüm olası triangulation'ların kombinatoryal patlamasına izin verme; makul bir max valence veya mevcut mimariye uygun güvenli bir çözüm kullan.
* Self-intersection testleri tüm mesh üzerinde brute-force yapılmamalı; mevcut BVH/spatial acceleration altyapısı varsa kullan.
* Sonlarda çok az ilerleme yapan sonsuz/çok uzun pass döngülerini engelle.

## Diagnostics

Mevcut debug/statistics sistemine uygunsa şu bilgileri takip etmek faydalı olur:

* current pass
* removed vertices
* local volume rejections
* generated-patch skips
* topology/quality rejections
* original/current volume
* global volume error
* signed volume drift
* pass süresi

Bunları yalnızca mimariye doğal şekilde uyuyorsa ekle; UI'ı gereksiz yere karmaşıklaştırma.

## Beklenen davranış

Genel akış:

```text
candidate vertex
→ inspect one-ring
→ skip if touching a triangle created in current pass
→ simulate vertex removal
→ triangulate cavity
→ validate geometry / quality / volume
→ commit removal
→ mark new patch with current pass
→ continue with other regions

pass complete
→ recompute full mesh volume
→ compare with original volume
→ accept pass or rollback
→ if accepted, start a new pass with previous patches unlocked
```

Önce mevcut kodu incele ve bu davranışı mevcut mimariye en az müdahaleyle entegre et.

Implementasyondan sonra kısa şekilde şunları raporla:

* edge-collapse akışında ne değişti,
* hangi mevcut bileşenler yeniden kullanıldı,
* vertex-removal/retriangulation akışı nerede implement edildi,
* pass protection ve rollback nasıl çalışıyor,
* önemli performans veya topology kararları.
