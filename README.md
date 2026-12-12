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

Yeni sürüm yayınlarken yalnızca `main.py` dosyasındaki `APP_VERSION` satırını güncelleyin. Örneğin:

```python
APP_VERSION = "V1.3.2"
```

1. Bu değişikliği `main` dalına kaydedin.
2. GitHub'da **Releases → Draft a new release** bölümünü açın.
3. Etiketi aynı sürümle oluşturun: örneğin `v1.3.2`. Hedef olarak `main` dalını seçin.
4. **Publish release** düğmesine basın.

GitHub Actions sürümü doğrudan `main.py` dosyasından okur. Uygulamanın Hakkında ekranındaki sürümü, Windows EXE dosya özelliklerini ve `version_info.txt` dosyasını otomatik oluşturur; ardından EXE'yi derleyip `BasitRadyo-win64.zip` paketini Release'e yükler. Sürüm etiketi ile `APP_VERSION` eşleşmezse derleme durur.

`version_info.txt` dosyasını veya başka bir sürüm dosyasını elle düzenlemeniz gerekmez.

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
