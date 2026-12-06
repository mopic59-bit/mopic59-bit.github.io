(async () => {
  try {
    const result = await fetch('catalog-data.gz');
    if (!result.ok) throw Error(String(result.status));
    const bytes = new Uint8Array(await result.arrayBuffer());
    const file = new Blob([bytes]);
    const data = bytes[0] === 0x1f && bytes[1] === 0x8b
      ? new Response(file.stream().pipeThrough(new DecompressionStream('gzip')))
      : new Response(file);
    window.CATALOG = await data.json();
    const app = document.createElement('script');
    app.src = 'app.js?v=2';
    document.head.append(app);
  } catch (error) {
    const listing = document.getElementById('listing');
    listing.textContent = '카탈로그를 불러오지 못했습니다. 페이지를 새로고침해 주세요.';
    listing.setAttribute('aria-busy','false');
    console.error(error);
  }
})();