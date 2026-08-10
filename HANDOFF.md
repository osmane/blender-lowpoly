# HANDOFF — Volume Limit Bölge Önceliği

> Tarih: 2026-08-10
>
> Depo: `G:\MyProject-G\blender-lowpoly`
>
> Branch / HEAD: `main` / `c3656fa`
>
> Durum: Çekirdek, panel, raporlama ve otomatik kabul uygulandı. Foreground
> gerçek-mesh kullanıcı kabulü bekliyor. Bu dosya tek kanonik handoff belgesidir.

## 1. Değiştirilemez kullanıcı isteği

Volume Limit modu aşağıdaki sırayla çalışmalıdır:

1. Daha önce collapse edilmemiş ve daha önce collapse edilmiş bir bölgeye
   komşu olmayan bir bölge bulunur.
2. Bu bölgedeki collapse'ın tek başına oluşturacağı mutlak hacim değişimi,
   arayüzde verilen bölge limitinin altında veya limite eşitse collapse kabul
   edilir.
3. Birinci kuralla collapse edilen bölgeye tekrar collapse uygulanmaz.
4. Birinci kural, genel hacim farkı kuralından önceliklidir.
5. Birinci kurala girmeyen aday, collapse sonrasında arayüzde verilen genel
   hacim farkı aşılmayacaksa kabul edilir.

Bu maddeler sadeleştirilerek başka bir davranışa dönüştürülmemelidir. Özellikle
"Minimum Retained Volume", "yalnız toplam hacmi korumak yeterlidir" veya
"yerel ve genel limitleri her adayda birlikte uygula" bu isteğin eşdeğeri
değildir.

## 2. Önceliğin kesin anlamı

Bu belgede "birinci koşul önceliklidir" şu mekanik anlama gelir:

- Birinci kuralın bölge, komşuluk ve yerel-limit koşullarının tamamını sağlayan
  en az bir aday varken ikinci kuralla collapse yapılmaz.
- Birinci kurala uygun aday, yerel hacim limitini aşmıyorsa genel hacim farkına
  bakılmadan kabul edilir.
- Dolayısıyla birinci kuralla kabul edilen collapse, o anda genel hacim farkını
  aşabilir. Bu bilinçli bir sonuçtur ve raporda saklanmamalıdır.
- Birinci kurala uygun olan fakat yerel limiti aşan aday ertelenir; birinci
  kuralın bütün uygun adayları tarandıktan sonra ikinci kural altında tekrar
  değerlendirilebilir.

Öncelik yalnız iki hacim kabul kuralı arasındadır. Link condition, manifold
koruması, duplicate/degenerated yüz kontrolü ve açıkça etkinleştirilmiş şekil
güvenliği kapıları hiçbir zaman atlanmaz.

## 3. "Bölge" için uygulanan test edilebilir tanım

Mevcut çekirdek semantik bir model bölgesi tanımıyor; yönlü `source -> target`
edge collapse ve onun etkilediği triangle patch'i ile çalışıyor. Bu nedenle
"bölge" uygulamada aşağıdaki gibi tanımlanmıştır:

- **Aday bölge:** `Topology.simulate()` tarafından üretilen
  `removed_faces + rewired_faces` patch'i.
- **Aynı bölge / tekrar:** Yeni aday patch'in daha önce birinci kuralla
  kilitlenmiş kararlı face kimliklerinden en az biriyle kesişmesi.
- **Komşu bölge:** Aday patch'teki canlı bir yüzün, daha önce kabul edilmiş bir
  collapse patch'indeki canlı bir yüzle en az bir mesh edge'i paylaşması.
  Yalnız tek vertex paylaşımı komşuluk sayılmamalıdır; aksi halde yasak alan
  gereksiz biçimde iki ring'e yayılır.
- **Kararlı kimlik:** Compact edilmiş sonuçtaki yeniden numara değil, çalışma
  topolojisindeki mevcut kalıcı face slot/index değerleri kullanılmalıdır.

Birinci kuralla kabul edilen patch'in kimlikleri kalıcı `priority_locked_faces`
kümesine eklenir. Sonraki hiçbir aday bu kümeyle kesişiyorsa ne birinci ne de
ikinci kuralla kabul edilebilir. Böylece "bu bölgeye tekrar collapse uygulanmaz"
sözleşmesi gerçekten sağlanır.

Her kabul edilen collapse ayrıca `all_collapsed_faces` geçmişine kaydedilir.
Birinci kuralın "daha önce collapse edilmiş bölgeye komşu değil" kontrolü bu
geçmişe göre yapılır. İkinci kuralla kabul edilmiş bölgeler de geçmiş collapse
sayılır.

Face kimliği tek başına yeterli olmayan adversarial bir topoloji testi ortaya
çıkarsa çözüm, orijinal face/vertex provenance bilgisini taşımaktır. Yakınlık
kuralını sessizce kaldırmak veya yalnız `source`/`target` vertex'ine indirgemek
kabul edilmez.

## 4. İki aşamalı karar akışı

### Aşama A — Bağımsız bölgelere tek geçiş

Mevcut QEM maliyeti ve deterministik tie-break sırası korunarak adaylar
değerlendirilir:

1. Topoloji ve etkin şekil güvenliği kapılarını çalıştır.
2. Aday patch daha önce collapse edilmişse Aşama A için uygun değildir.
3. Aday patch daha önce collapse edilmiş bir patch'e edge-komşuysa Aşama A için
   uygun değildir.
4. `abs(delta_volume) / abs(initial_closed_volume)` değerini hesapla.
5. Değer arayüzdeki tek-bölge limitinden küçük veya eşitse collapse'ı hemen
   kabul et.
6. Patch'i tekrar collapse edilemeyecek biçimde kilitle ve collapse geçmişini
   güncelle.
7. Yerel limiti aşan veya komşuluk nedeniyle uygun olmayan adayı ikinci aşama
   için kaybetme; `mark_rejected()` ile kalıcı olarak kuyruktan silme.

Aşama A, bütün güncel adaylar arasında bu kuralla kabul edilebilecek aday
kalmayana kadar sürer. Yalnız heap'ten o anda çıkan ilk adayın uygun olmaması,
Aşama A'nın bittiği anlamına gelmez.

### Aşama B — Genel hacim farkı

Aşama A tükendikten sonra kalan adaylar mevcut deterministik QEM sırasıyla
değerlendirilir:

1. Aşama A tarafından kilitlenmiş bölgeyle kesişen aday her durumda reddedilir.
2. Topoloji ve etkin şekil güvenliği kapıları yine zorunludur.
3. Aday toplam hacmi hesaplanır:

   ```text
   candidate_volume = current_closed_volume + delta_volume
   candidate_total_drift =
       abs(candidate_volume - initial_closed_volume)
       / abs(initial_closed_volume)
   ```

4. `candidate_total_drift`, arayüzdeki genel hacim farkı limitinden küçük veya
   eşitse collapse kabul edilir; üstündeyse reddedilir.
5. Kabul edilen patch collapse geçmişine eklenir.

Genel fark simetriktir: hacim azalması ve artışı aynı mutlak kurala tabidir.
Eşik eşitliği sayısal tolerans içinde kabul edilmelidir.

Aşama B başladıktan sonra yeniden Aşama A'ya dönülmez. Aşama A bütün mesh için
önceden tüketilmiş olur; Aşama B'deki yeni collapse'lar geçmiş kümeyi yalnız
büyüttüğünden yeni bir bağımsız bölge oluşturmuş sayılmaz.

## 5. Arayüz sözleşmesi

Volume Limit seçildiğinde iki hacim alanı doğrudan görünmelidir:

- `Max Volume Change Per Independent Region`
  (`max_local_volume_drift`): Aşama A'daki tek collapse için limit.
- `Max Total Volume Drift`
  (`max_total_volume_drift`): Aşama B'deki başlangıç hacmine göre birikmiş
  mutlak fark limiti.

Önerilen varsayılanlar mevcut sayısal değerleri koruyabilir:

- Tek bağımsız bölge: `%0.5`
- Genel hacim farkı: `%1`

Ancak bu değerler kullanıcı kabulü olmadan ürün açısından ideal ilan
edilmemelidir.

Volume Limit modunda:

- `Minimum Retained Volume` ana karar kapısı olmaktan çıkarılmalı ve panelden
  kaldırılmalıdır.
- `Limit Volume Change Per Collapse` opt-in anahtarı kaldırılmalı veya uyumluluk
  için yalnız eski veri alanı olarak tutulmalıdır; Aşama A yerel limiti modun
  zorunlu davranışıdır.
- Eski sahne ayarları yeni anlama sessizce çevrilmemelidir. Tek yönlü `%90`
  minimum-retained değeri, simetrik `%10` genel fark ile matematiksel olarak
  eşdeğer değildir.
- Triangle Target, Volume Limit modunda durma hedefi değildir.
- `Preserve Surface Shape` bağımsız bir güvenlik tercihi olarak kalabilir;
  hacim kurallarının yerine geçmez.

Sonuç paneli en az şunları göstermelidir:

- Aşama A ile kabul edilen collapse sayısı.
- Aşama B ile kabul edilen collapse sayısı.
- Tekrar kilidi nedeniyle reddedilen aday sayısı.
- Komşuluk nedeniyle Aşama B'ye ertelenen aday sayısı.
- Son genel mutlak hacim farkı.
- Aşama A'nın genel limit üstünde kabul yapıp yapmadığı.
- Nihai triangle sayısı ve durma nedeni.

## 6. Uygulama sonucu

2026-08-10 tarihindeki çalışma ağacında:

- `core/simplify.py` Aşama A ve Aşama B'yi ayrı aday kuyruklarıyla yürütür.
- `CollapseRegionTracker`, collapse geçmişini ve Aşama A kilitlerini kararlı
  face-slot kimlikleriyle tutar; komşuluğu ortak mesh edge'iyle hesaplar.
- Aşama A yerel limiti geçen bağımsız patch'i genel farka bakmadan kabul eder.
- Aşama B yalnız simetrik `max_total_volume_drift` kapısını kullanır.
- Genel farka takılan aday, başka kabul current volume değerini değiştirdiyse
  tekrar denenir; geçici ret kalıcı heap reddine çevrilmez.
- Eski minimum-retained alanı ve opt-in yerel-limit anahtarı uyumluluk için
  saklanır ancak Volume Limit kararına katılmaz ve panelde gösterilmez.
- Rapor priority/total kabul, adjacency/local erteleme, region-lock ve öncelik
  nedeniyle genel-limit aşımı sayaçlarını taşır.

## 7. Uygulanan yapı

1. Yerel ve genel kararlar `VolumeState.evaluate_max_local_volume_drift()` ve
   `evaluate_max_total_volume_drift()` olarak bağımsız, state değiştirmeyen
   fonksiyonlara ayrıldı.
2. `CollapseRegionTracker` kararlı patch kimliği, edge-komşuluk ve kilit
   geçmişini tutuyor.
3. Aşama A'da adjacency ve local-limit adayları kalıcı heap reddine çevrilmeden
   erteleniyor; tekrar kilidine giren aday hard reject oluyor.
4. Aşama A tükendiğinde Aşama B kuyruğu güncel topolojinin bütün canlı
   yönlerinden yeniden kuruluyor.
5. QEM birinci sıralama anahtarı, valans tie-break, deterministic
   `source/target` sırası ve stale-version güvenliği korundu.
6. Genel farka takılan kayıtlar, başka bir kabul current volume değerini
   değiştirdiğinde `restore_records()` ile yeniden değerlendiriliyor.
7. `VolumeState.accept()` yalnız gerçek kabulden sonra bir kez çağrılıyor;
   reddedilen/ertelenen aday state değiştirmiyor.

Performans uğruna iki aşamayı tek koşula indirgemek kabul edilmez. Gerekirse
önce doğru referans uygulama kurulmalı, sonra mevcut performans harness'ı ile
optimizasyon yapılmalıdır.

## 8. Zorunlu otomatik kabul testleri

En az aşağıdaki vakalar eklenmeden görev tamamlanmış sayılmaz:

1. Taze ve komşu olmayan bölge + yerel fark eşik altında + genel fark eşik
   üstünde: Aşama A kabul eder. Bu test önceliğin ana kanıtıdır.
2. Aynı koşulda yerel fark tam eşikte: kabul edilir.
3. Aşama A ile kabul edilen patch'e tekrar gelen aday, genel limit uygun olsa da
   reddedilir.
4. Önceki collapse'a edge-komşu aday Aşama A ile kabul edilmez.
5. Komşu adayın genel farkı limit altındaysa Aşama B kabul eder.
6. Taze adayın yerel farkı limit üstündeyse Aşama A erteler; genel fark limit
   altındaysa Aşama B kabul eder.
7. Aşama B'de genel fark tam eşikte kabul, eşik üstünde ret verir.
8. Pozitif ve negatif hacim farkları aynı mutlak büyüklükte aynı sonucu verir.
9. Aşama A kabulü genel farkı aşmışsa rapor bunu açıkça gösterir; Aşama B ancak
   bir aday farkı yeniden limit içine getiriyorsa kabul edebilir.
10. Reddedilen ve ertelenen aday topoloji, volume state, region history veya
    Blender mesh'ini değiştirmez.
11. Aynı input ve ayarlar aynı collapse sırasını ve byte-identical çıktıyı verir.
12. Bölge kilidi sonsuz döngü veya sürekli yeniden-heap'e ekleme üretmez.
13. Blender paneli iki limiti gösterir ve operatör değerleri çekirdeğe doğru
    aktarır.
14. Mevcut manifold, transaction, Undo ve install testleri geçmeye devam eder.

Testler yalnız ret sayısına bakmamalı; kabulün hangi aşamadan geldiğini ve bölge
geçmişinin nasıl değiştiğini doğrudan doğrulamalıdır.

## 9. Durma nedenleri

Raporlama en az şu durumları ayırmalıdır:

- `independent_region_pass_complete`: Aşama A bitti, Aşama B'ye geçildi.
- `total_volume_limit_reached`: Kalan adaylar genel farkı aşıyor.
- `region_lock_exhausted`: Kalan adaylar Aşama A kilitli bölgelerle çakışıyor.
- `quality_budget_exhausted`: Topoloji veya etkin şekil kapıları nedeniyle aday
  kalmadı.

Ara aşama geçişi nihai `stop_reason` değildir;
`independent_region_pass_complete` alanıyla raporlanır.

## 10. Uygulama ve doğrulama durumu

Tamamlanan otomatik doğrulama:

- Core volume/topology/QEM/gates/simplify setlerinin tamamı geçti.
- Önceliğin genel limiti aşabildiği, aynı patch'in kilitlendiği, edge-komşu
  patch'in Aşama B'ye kalabildiği ve minimum-retained alanının karara katılmadığı
  doğrudan test edildi.
- Blender 5.0.1 background geometri, ana döngü, operatör ve transaction testleri
  geçti.
- `dist/low-poly-mesh-optimizer-0.2.0.zip` yeniden üretildi; temiz Blender
  sürecinde install/enable/disable testi geçti.
- Bir warm-up ve iki ölçümlü determinism koşusu
  `results/performance/volume-region-policy-acceptance/` altına yazıldı.

| Girdi | Son üçgen | Aşama A/B | Genel fark | Core medyan | Durma nedeni |
|---|---:|---:|---:|---:|---|
| 108 | 80 | 8 / 6 | `%0` | `0,067 sn` | `total_volume_limit_reached` |
| 972 | 754 | 95 / 14 | `%0` | `0,666 sn` | `region_lock_exhausted` |
| 10.092 | 7.694 | 1.165 / 34 | `%0` | `8,381 sn` | `region_lock_exhausted` |

İki ölçüm her girdi içinde aynı rapor, sayaç ve output fingerprint'i üretti.
Ampirik core-time ölçek üssü `1,066` oldu.

Kalan kabul kapısı: Foreground Blender'da kullanıcıyla gerçek mesh üzerinde
Aşama A+B görsel sonucu incelenmelidir. Kullanıcı kabulü gelmeden ürün davranışı
tamamlandı ilan edilmez.

Kullanılabilecek mevcut komutlar:

```powershell
python .\tests\test_core_volume.py
python .\tests\test_core_simplify.py
python .\tests\test_core_topology.py
python .\tests\test_core_qem.py
python .\tests\test_core_gates.py
python .\tests\test_addon_install.py
```

Blender test komutları ve foreground kabul ayrıntıları
`docs/MANUAL-ACCEPTANCE.md` ile `tests/run_blender_tests.py` içindedir.

## 11. Korunacak sınırlar

- Yalnız kapalı, üçgenlenmiş ve desteklenen manifold mesh sözleşmesi korunur.
- Endpoint-preserving yönlü collapse sözleşmesi kullanıcı onayı olmadan
  değiştirilmez.
- Mevcut QEM, valans tie-break, exact refresh frontier ve heap compaction
  iyileştirmeleri korunur; yeni politika kanıtlanmadan performans gerekçesiyle
  kaldırılmaz.
- Blender işleminde preflight, rollback ve tek Undo sözleşmesi korunur.
- Organik şekil koruma ayarları bu iki hacim kuralını sessizce değiştiremez.
- Eski benchmark sonuçları `results/performance/` altında tarihsel kanıt olarak
  kalır; ürün davranışını tanımlayan handoff olarak kullanılmaz.

## 12. Tamamlanma tanımı

Görev ancak aşağıdakilerin tamamı sağlanınca bitmiştir:

- İki aşamalı öncelik kodda açıkça vardır.
- Birinci kuralla collapse edilen bölge tekrar collapse edilemez.
- Daha önce collapse edilmiş bölge komşuluğu test edilmiş ve raporlanmıştır.
- Aşama A yerel limite, Aşama B simetrik genel hacim farkına göre çalışır.
- Aşama A'nın genel limitten gerçekten öncelikli olduğu adversarial testle
  kanıtlanmıştır.
- UI yalnız kullanılan iki hacim limitini açık anlamlarıyla gösterir.
- Core ve Blender otomatik testleri geçer.
- Gerçek mesh üzerinde kullanıcı görsel kabulü alınır.

Bu koşullardan biri eksikse "istenen Volume Limit davranışı uygulandı" denmez.
