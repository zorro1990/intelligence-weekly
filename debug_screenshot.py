#!/usr/bin/env python3
"""调试截图脚本 - 检查实际页面效果"""
from playwright.sync_api import sync_playwright
import time

def capture_pages():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})

        pages_to_capture = [
            ('http://localhost:8000/', 'dashboard.png'),
            ('http://localhost:8000/reports', 'reports.png'),
            ('http://localhost:8000/items', 'items.png'),
            ('http://localhost:8000/clusters', 'clusters.png'),
            ('http://localhost:8000/search', 'search.png'),
        ]

        for url, filename in pages_to_capture:
            print(f"Capturing {url}...")
            try:
                page.goto(url, wait_until='networkidle', timeout=30000)
                time.sleep(1)  # 等待JavaScript执行
                page.screenshot(path=f'/Users/zorro/Desktop/4399/情报调研/{filename}', full_page=True)
                print(f"  Saved to {filename}")
            except Exception as e:
                print(f"  Error: {e}")

        browser.close()
        print("\nAll screenshots saved!")

if __name__ == '__main__':
    capture_pages()
