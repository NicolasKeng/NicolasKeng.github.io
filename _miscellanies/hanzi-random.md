---
title: "汉字条件随机"
collection: miscellanies
permalink: /miscellanies/hanzi-random/
date: 2026-11-11
excerpt_separator: <!--more-->
---
一个按字表或 Unicode 区块随机抽取汉字，并查看读音、释义与字书资料的小工具。
<!--more-->

<style>
  .hanzi-random {
    --hz-accent: #147da8;
    --hz-accent-dark: #0d5f81;
    --hz-line: #dce4e8;
    --hz-soft: #f5f8f9;
    max-width: 50rem;
  }

  .hanzi-random__intro { margin: 0 0 1.5rem; color: #596269; }

  .hanzi-random__grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.75rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .hanzi-random__link {
    min-height: 4.6rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.9rem 1rem;
    border: 1px solid var(--hz-line);
    border-radius: 0.35rem;
    color: #20272b;
    background: #fff;
    text-decoration: none;
    transition: border-color 140ms ease, color 140ms ease, background 140ms ease;
  }

  .hanzi-random__link:hover {
    border-color: var(--hz-accent);
    color: var(--hz-accent-dark);
    background: #f3fafc;
  }

  .hanzi-random__link span:first-child {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans SC", "Microsoft YaHei", sans-serif;
    font-weight: 750;
  }

  .hanzi-random__link span:last-child { color: #879198; font-size: 1.2rem; }

  .hanzi-random__status {
    min-height: 1.6em;
    margin: 0.9rem 0 0;
    color: #707a80;
    font-size: 0.82rem;
  }

  @media (max-width: 600px) {
    .hanzi-random__grid { grid-template-columns: 1fr; }
  }
</style>

<section class="hanzi-random" data-hanzi-random>
  <p class="hanzi-random__intro">请选择一种类型，点击后将会在该类型中随机抽一个字并显示。</p>

  <ul class="hanzi-random__grid">
    <li><a class="hanzi-random__link" href="{{ '/miscellanies/hanzi-random/character/?set=level1' | relative_url }}" data-hanzi-set="level1"><span>一级字随机</span><span aria-hidden="true">→</span></a></li>
    <li><a class="hanzi-random__link" href="{{ '/miscellanies/hanzi-random/character/?set=level2' | relative_url }}" data-hanzi-set="level2"><span>二级字随机</span><span aria-hidden="true">→</span></a></li>
    <li><a class="hanzi-random__link" href="{{ '/miscellanies/hanzi-random/character/?set=level3' | relative_url }}" data-hanzi-set="level3"><span>三级字随机</span><span aria-hidden="true">→</span></a></li>
    <li><a class="hanzi-random__link" href="{{ '/miscellanies/hanzi-random/character/?set=8105' | relative_url }}" data-hanzi-set="8105"><span>8105随机</span><span aria-hidden="true">→</span></a></li>
    <li><a class="hanzi-random__link" href="{{ '/miscellanies/hanzi-random/character/?set=basic' | relative_url }}" data-hanzi-set="basic"><span>CJK Basic随机</span><span aria-hidden="true">→</span></a></li>
    <li><a class="hanzi-random__link" href="{{ '/miscellanies/hanzi-random/character/?set=exta' | relative_url }}" data-hanzi-set="exta"><span>CJKExtA随机</span><span aria-hidden="true">→</span></a></li>
  </ul>

  <p class="hanzi-random__status" data-hanzi-status aria-live="polite"></p>
</section>

<script>
  (() => {
    const root = document.querySelector("[data-hanzi-random]");
    if (!root) return;

    const detailPath = "{{ '/miscellanies/hanzi-random/character/' | relative_url }}";
    const basicManifestUrl = "{{ '/assets/data/hanzi-basic/manifest.json' | relative_url }}";
    const extaManifestUrl = "{{ '/assets/data/hanzi-exta/manifest.json' | relative_url }}";
    const status = root.querySelector("[data-hanzi-status]");
    let manifestPromise;
    let extaManifestPromise;

    const choose = (items) => {
      if (window.crypto?.getRandomValues) {
        const value = new Uint32Array(1);
        window.crypto.getRandomValues(value);
        return items[value[0] % items.length];
      }
      return items[Math.floor(Math.random() * items.length)];
    };

    const poolFor = async (set) => {
      if (set === "exta") {
        if (!extaManifestPromise) {
          extaManifestPromise = fetch(extaManifestUrl).then((response) => {
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return response.json();
          });
        }
        const manifest = await extaManifestPromise;
        return Array.from(manifest.pools.exta || "");
      }
      if (!manifestPromise) {
        manifestPromise = fetch(basicManifestUrl).then((response) => {
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          return response.json();
        });
      }
      const manifest = await manifestPromise;
      return Array.from(manifest.pools[set] || "");
    };

    root.querySelectorAll("[data-hanzi-set]").forEach((link) => {
      link.addEventListener("click", async (event) => {
        event.preventDefault();
        const set = link.dataset.hanziSet;
        status.textContent = "正在读取字库。";
        let pool;
        try {
          pool = await poolFor(set);
        } catch {
          status.textContent = "字库读取失败，请稍后再试。";
          return;
        }
        if (!pool.length) {
          status.textContent = "这个类型暂时没有可用字条。";
          return;
        }
        window.location.href = `${detailPath}?char=${encodeURIComponent(choose(pool))}&set=${encodeURIComponent(set)}`;
      });
    });
  })();
</script>
