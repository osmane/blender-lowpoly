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

`Optimization Goal > Volume Limit` seçildiğinde `Minimum Retained Volume`
varsayılan `%90` olur. Bu mod üçgen hedefini yok sayar; başlangıç mutlak
hacminin seçilen oranından daha azını bırakacak adayları reddeder ve uygun aday
kalmayana kadar devam eder. Bu modda yalnız yapısal topoloji/dejenere kontrolleri
ve minimum hacim tabanı çalışır; normal ve yüzey kalite kapıları uygulanmaz.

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
