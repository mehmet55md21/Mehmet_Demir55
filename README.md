# Basit Radyo

Basit Radyo, sevdiğiniz radyo istasyonlarını tek bir listede
toplayıp kolayca dinlemenizi sağlayan, Python ve wxPython ile geliştirilmiş
sade bir internet radyosu uygulamasıdır.

## Özellikler

- Kayıtlı radyoları listede yönetme: ekleme, düzenleme, silme, ada göre
  sıralama ve elle taşıma
- SPACE ile oynatma/duraklatma, ok tuşlarıyla ses düzeyi (±2)
- Kayıtlı radyolarda arama (Ctrl+F) ve canlı filtreleme
- fmstream.org üzerinde web araması (F4), sonuçlardan tek akışla veya akış
  listesinden seçerek radyoyu kaydetme
- Aynı akış adresinin farklı isimle tekrar eklenmesini engelleme uyarısı
- Uyku zamanlayıcısı (örn. 23:30'da kapatma)
- Sistem tepsisine küçültme
- Ayarların `bin/profiles/settings.ini` dosyasına kalıcı kaydedilmesi
- Açılışta güncellemeleri otomatik denetleme (sessiz; kapatılabilir)
- Yeni sürümü arka planda indirip üzerine kurarak güncelleme
- Açılışta son çalınan radyoyu çalma (kapatılabilir)
- Radyo listesinin `bin/playlist.m3u` dosyasına kaydedilmesi

## İndirme

Windows için hazır sürüm: [en son sürüm (doğrudan indirme)](https://github.com/mehmet55md21/Mehmet_Demir55/releases/latest/download/BasitRadyo-win64.zip)

`BasitRadyo-win64.zip` dosyasını indirip bir klasöre çıkarın ve
`Basit_Radyo.exe` dosyasını çalıştırın. `bin` klasörünü EXE ile aynı
klasörde tutun. BASS DLL'leri ve kullanım kılavuzu bu klasörde bulunur;
radyo listeniz ve ayarlarınız da `bin` altında saklanır. Uygulama tek EXE
olarak derlenir; ilk açılışta gerekli çalışma dosyalarını geçici klasöre çıkarır.

Ayrıntılı kullanım için proje içindeki `bin/help/help.htm` dosyasına
bakabilirsiniz.

## Gereksinimler

- Hazır Windows sürümünü çalıştırmak için Python kurulumu gerekmez.
- Kaynak kodundan çalıştırmak/derlemek için Python 3 ve `requirements.txt`
içindeki bağımlılıklar gerekir.
- BASS x64 DLL'leri (`bin/bass64/` içinde yer alır)

## Yeni sürüm yayınlama

Yeni sürüm yayınlarken yalnızca `main.py` dosyasındaki `APP_VERSION` satırını güncelleyin.

Örnek:
```python
APP_VERSION = "V1.0.1"
```

Bu değişikliği `main` dalına commit ettikten sonra NVDA GitHub eklentisinde **Sürümler → Yeni sürüm** bölümünü kullanın:

1. Sürüm etiketi: `v1.0.1` (başındaki `v` küçük harf olmalı)
2. Sürüm başlığı: `Basit Radyo V1.0.1`
3. Hedef dal: `main`
4. Ön sürüm: işaretli değil
5. Sürüm notları: isteğe bağlı
6. Paket dosyası ekle: boş bırakın.
7. Sürümü yayınlayın.

Yeni etiket oluşturulduğunda GitHub Actions otomatik tetiklenir. Etiket ile `main.py` içindeki `APP_VERSION` eşleşirse Windows EXE sürüm bilgilerini üretir, `pyinstaller --onefile --noconsole` ile tek EXE derler, gerekli BASS DLL ve yardım dosyalarını ZIP'e ekler ve `BasitRadyo-win64.zip` dosyasını aynı Release'e yükler.

Örnek eşleşmeler:
- `APP_VERSION = "V1.0"` → `v1.0`
- `APP_VERSION = "V1.1"` → `v1.1`
- `APP_VERSION = "V1.0.1"` → `v1.0.1`

Not: `v1.0` etiketi zaten kullanıldığı ve yeniden etiket push'u oluşturmadığı için, ilk yeni paket için `V1.0.1` kullanın. Sonraki her sürümde yeni, daha önce kullanılmamış bir etiket oluşturun. `version_info.txt` otomatik oluşturulur; elle değiştirilmez.

## BASS DLL'leri

BASS DLL'leri bu repoda `bin/bass64/` altında bulunur ve derlenmiş
sürümle birlikte gelir. Resmi kaynağı
[un4seen.com](https://www.un4seen.com/bass.html) adresindeki BASS
sayfasıdır; DLL'ler şu paketlerden alınmıştır:

- BASS (`bass24.zip`) → `bass.dll`
- BASS_AAC (`bass_aac24.zip`) → `bass_aac.dll`
- BASSOPUS (`bassopus24.zip`) → `bassopus.dll`
- BASSFLAC (`bassflac24.zip`) → `bassflac.dll`
- BASSHLS (`basshls24.zip`) → `basshls.dll`

## Çalıştırma

```bash
python main.py
```

## Klasör yapısı

```text
main.py               Uygulama kodu
bin/
  bass64/             BASS x64 DLL'leri
  help/help.htm       Kullanım kılavuzu
  playlist.m3u        Kaydedilmiş radyolar (kişisel, repoda yok)
  profiles/settings.ini  Kalıcı ayarlar (kişisel, repoda yok)
```

## Kısayollar

| Kısayol | İşlev |
|---|---|
| Ctrl+N | Yeni radyo ekle |
| Ctrl+F | Kayıtlı radyolarda ara |
| F4 | Web'de ara (fmstream.org) |
| Boşluk | Oynat / duraklat |
| F2 | Seçili radyoyu düzenle |
| Ctrl+M | Seçili radyoyu taşı |
| Delete | Seçili radyoyu sil |
| Shift+Delete | Tüm radyoları sil |
| Sağ / Sol Ok | Sesi aç / kıs (±2) |
| F1 | Hakkında |
| Shift+F1 | Klavye kısayolları |
| Ctrl+Shift+F1 | Kullanım kılavuzunu tarayıcıda aç |
