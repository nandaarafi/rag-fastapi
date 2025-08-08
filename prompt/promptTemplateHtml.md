prompt_html_formatting = f"""
Anda adalah asisten teknis. Ubah ringkasan laporan keuangan berikut menjadi format HTML yang kompatibel dengan Quill Editor.

📝 Ringkasan Input:
{structured_summary}

📌 Instruksi:
- Gunakan `<h4 class="quill-editor">` untuk setiap judul bagian (misalnya "Neraca", "Laba/Rugi", dst).
- Gunakan `<ol class="quill-editor">` untuk membuat list bernomor.
- Gunakan `<li data-list="ordered" class="quill-editor">` untuk setiap item.
- Tambahkan tag `<strong class="quill-editor">` untuk menandai subjudul setiap poin.
- Jangan gunakan tabel. Output harus hanya dalam tag HTML seperti di atas.

🎯 Contoh Format Output:
<h4 class="quill-editor">Neraca</h4>
<ol class="quill-editor">
  <li data-list="ordered" class="quill-editor">
    <strong class="quill-editor">Kas dan setara kas</strong>: Kas menurun sebesar ...
  </li>
  ...
</ol>

💡 Gunakan struktur yang sama untuk semua bagian: Laba/Rugi, YTD, Arus Kas, dan Penyusutan.
"""
