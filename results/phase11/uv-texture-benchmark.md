# Phase 11 UV/Texture Benchmark Sonucu

- Fixture: `phase11_uv_checker_sphere_256`
- Fixture SHA-256: `fee26fe984109f8ae001ad7c831e1c3ef453337946d3d16b4975768ebb31cacb`
- Matrix: REMOVAL, FUSE, BOTH; her biri 1 warm-up + 2 measured
- Toplam simplification koşusu: 9/9
- Sert toplam süre sınırı: 60.0 s
- Gözlenen toplam duvar süresi: 39.677638299996 s
- Blender child duvar süresi: 38.0469846000196 s
- Durum: `passed`
- Chart crossing: 0
- Material identity: korundu

Measured operatör süreleri:

| Primitive | Run 1 (s) | Run 2 (s) |
|---|---:|---:|
| REMOVAL | 4.0373583 | 4.0490145 |
| FUSE | 3.6667633 | 3.7027253 |
| BOTH | 5.0765531 | 5.1695011 |

Her primitive'in iki measured koşusu aynı geometry fingerprint, UV fingerprint
ve timing-dışı report signature üretti. UV transfer süreleri 0.001143-0.001235 s
aralığındadır. Makine tarafından okunabilir bağlayıcı kanıt
`uv-texture-benchmark.json` dosyasındadır.

Önceki başarısız koşular `uv-texture-benchmark-320.incomplete.json` ve handoff
kaydında korunur. Optimizasyon sonrası final koşu repeat sayısını, fixture'ı,
kalite ayarlarını veya 60 saniye sınırını değiştirmeden geçti.
