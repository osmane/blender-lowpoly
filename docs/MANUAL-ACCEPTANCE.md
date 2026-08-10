# Blender Manuel Kabul

## Kurulum paketi

Repo kökünde:

```powershell
.\tools\build_addon.ps1
```

Komut `dist/low-poly-mesh-optimizer-0.2.0.zip` üretir. Blender 5.0.1 içinde:

1. `Edit > Preferences > Add-ons` sayfasını aç.
2. Sağ üst menüden `Install from Disk` seç.
3. Üretilen ZIP'i seç ve **Low-Poly Mesh Optimizer** eklentisini etkinleştir.
4. 3D View'da `N > Low-Poly` panelini aç.

`Optimization Goal > Volume Limit` seçildiğinde panel iki zorunlu limit gösterir:

- `Max Volume Change Per Independent Region` varsayılan `%0,5`.
- `Max Total Volume Drift` varsayılan `%1`.

İlk geçiş yalnız daha önce collapse edilmemiş ve önceki collapse patch'lerine
edge-komşu olmayan bölgeleri seçer. Tek collapse farkı ilk limitin altındaysa
genel limite bakmadan kabul eder ve patch'i tekrar collapse edilemeyecek biçimde
kilitler. Bu geçiş bütün mesh için tükendikten sonra ikinci geçiş başlar; kalan
adayları başlangıç hacmine göre simetrik genel fark limitiyle değerlendirir.
Triangle Target ve eski `Minimum Retained Volume` bu modun kararına katılmaz.

`Advanced / Shape Protection` bölümündeki `Preserve Surface Shape`, normal
flip, minimum üçgen açısı, sampled surface
  distance ve normal-deviation kapılarını açar. `Max Surface Distance`, BBox
  diagonal oranıdır.

Sonuç paneli priority/total kabul sayılarını, region-lock retlerini, komşuluk ve
yerel-limit ertelemelerini, son genel farkı ve ilk geçişin genel limiti aşıp
aşmadığını göstermelidir. `total_volume_limit_reached`,
`region_lock_exhausted` ve gerekirse `shape_budget_exhausted` nedenleri ayrı
görünmelidir.

Balanced (`%0,05` collapse hacmi, `%0,5` BBox, `20°`) ve Conservative
(`%0,01`, `%0,2`, `12°`) değerleri yalnız ölçüm adaylarıdır; foreground siluet
ve özellik kabulü alınmadan ürün varsayılanı/preset'i sayılmaz.

Desteklenen obje Object Mode'da aktif, scale uygulanmış, modifiersız, tamamen
üçgenlenmiş, tutarlı yönlendirilmiş ve kapalı/watertight olmalıdır. Bu sürüm UV,
shape key, vertex group, çoklu materyal veya özel mesh attribute kabul etmez.

## Tek-adımlı Undo kabul harness'ı

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --factory-startup --python .\tests\manual_addon_acceptance.py
```

Açılan mesajda yalnız `Optimize and Verify` düğmesine bir kez bas. Harness:

- gerçek `object.low_poly_optimize` operatörünü UI event'iyle çalıştırır;
- 20 üçgeni 18 üçgene indiren tek commit'i doğrular;
- shared mesh data kullanan kardeş objenin değişmediğini doğrular;
- tam bir Blender Undo çağırır;
- geometri ve shared-data bağlantısının geri geldiğini doğrular.

Sonuç `results/phase1/foreground-addon-undo.json` dosyasına yazılır. Bu test
geçmeden Dilim 7 foreground kabulü tamamlandı sayılmaz.

Bu araç örneklemeli yüzey mesafesi uygular; sürekli Hausdorff veya global
self-intersection bulunmadığı garantisi vermez.
