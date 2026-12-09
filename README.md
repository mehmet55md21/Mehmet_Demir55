# Basit Radyo

Basit Radyo **V1.0**, sevdiğiniz radyo istasyonlarını tek bir listede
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
- Radyo listesinin `bin/playlist.m3u` dosyasına kaydedilmesi

Ayrıntılı kullanım için proje içindeki `bin/help/help.htm` dosyasına
bakabilirsiniz.

## Gereksinimler

- Python 3
- wxPython (`pip install wxPython`)
- BASS x64 DLL'leri (aşağıya bakınız)

## BASS DLL kurulumu

BASS kütüphaneleri lisans koşulları nedeniyle bu repoda yer almaz.
[un4seen.com](https://www.un4seen.com/bass.html) adresindeki resmi
siteden şu paketleri indirip içlerindeki **x64** klasörlerindeki DLL'leri
`bin/bass64/` klasörüne kopyalayın:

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
  bass64/             BASS x64 DLL'leri (repoda yok, yukarıya bakınız)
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
