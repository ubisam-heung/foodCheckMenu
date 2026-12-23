import os
import time
import datetime
import requests
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# config_secret.py에서 민감 정보 import 
from config_secret import MENU_PAGE_URL, MENU2_PAGE_URL, IMG_DOMAIN_FILTER


def pick_first_restaurant(thumbs):
    """지하1층식당: 도메인 필터 후 두 번째 이미지(없으면 첫 번째)."""
    filtered = [t['src'] for t in thumbs if IMG_DOMAIN_FILTER in t['src']]
    if len(filtered) >= 2:
        return filtered[1]
    return filtered[0] if filtered else None


def pick_second_restaurant(thumbs):
    """2층식당(카카오 채널): 프로필 원본 이미지(img_xl)가 그날의 메뉴 이미지."""
    for t in thumbs:
        if t['alt'] == '프로필이미지' and 'thumb/' not in t['src']:
            return t['src']
    return None


# 이름, 페이지 URL, 이미지 선택자, 이미지 선택 함수, 저장 폴더, 로딩 대기(초) (지하1층식당은 기존 경로 유지)
RESTAURANTS = [
    {'name': 'restaurant1', 'url': MENU_PAGE_URL, 'selector': 'img.img_thumb',
     'pick': pick_first_restaurant, 'dir': 'public', 'wait': 2},
    {'name': 'restaurant2', 'url': MENU2_PAGE_URL, 'selector': 'img.img_thumb',
     'pick': pick_second_restaurant, 'dir': 'public/r2', 'wait': 2},
]


def dump_diagnostics(driver, name):
    """실패 시 원인 파악용: 현재 URL/제목/HTML 일부 출력 + 스크린샷 저장."""
    try:
        print(f"[{name}] 진단: url={driver.current_url} title={driver.title!r}")
        print(f"[{name}] 진단: html={driver.page_source[:500]!r}")
        os.makedirs('debug', exist_ok=True)
        driver.save_screenshot(f'debug/{name}.png')
    except Exception as e:
        print(f"[{name}] 진단 수집 실패: {e}")


def get_thumbs(driver, restaurant):
    try:
        driver.get(restaurant['url'])
    except TimeoutException:
        # eager 로딩이라도 타임아웃이면 현재까지 로드된 DOM으로 계속 시도
        print(f"[{restaurant['name']}] 페이지 로드 타임아웃, 현재 DOM으로 진행")
    try:
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, restaurant['selector'])))
    except TimeoutException:
        print(f"[{restaurant['name']}] 이미지 요소 대기 타임아웃")
    time.sleep(restaurant['wait'])
    thumbs = [
        {'src': img.get_attribute('src'), 'alt': img.get_attribute('alt') or ''}
        for img in driver.find_elements(By.CSS_SELECTOR, restaurant['selector'])
    ]
    # 진단용: 접속한 최종 URL, 페이지 제목, 찾은 이미지 수
    print(f"[{restaurant['name']}] url={driver.current_url} title={driver.title!r} imgs={len(thumbs)}")
    return thumbs


def fetch_one(driver, restaurant):
    thumbs = get_thumbs(driver, restaurant)
    img_url = restaurant['pick'](thumbs)
    if not img_url:
        print(f"[{restaurant['name']}] 원본 이미지 URL을 찾을 수 없습니다.")
        dump_diagnostics(driver, restaurant['name'])
        return False
    os.makedirs(restaurant['dir'], exist_ok=True)
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    img_filename = f"{restaurant['dir']}/{today_str}.jpg"
    response = requests.get(img_url, timeout=30)
    response.raise_for_status()
    with open(img_filename, "wb") as img_file:
        img_file.write(response.content)
    print(f"[{restaurant['name']}] 이미지가 {img_filename}로 저장되었습니다.")
    return True


def main(pending):
    """pending 식당들을 처리하고, 실패한 식당 목록을 반환."""
    options = webdriver.ChromeOptions()
    options.add_argument('--headless=new')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--window-size=1920,1080')
    options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                         '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')
    options.page_load_strategy = 'eager'
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    driver.set_page_load_timeout(30)
    driver.set_script_timeout(30)
    failed = []
    try:
        for restaurant in pending:
            try:
                if not fetch_one(driver, restaurant):
                    failed.append(restaurant)
            except Exception as e:
                print(f"[{restaurant['name']}] 실패: {e}")
                dump_diagnostics(driver, restaurant['name'])
                failed.append(restaurant)
    finally:
        driver.quit()
    return failed


if __name__ == "__main__":
    pending = RESTAURANTS
    RETRIES = 5
    for i in range(RETRIES):  # 5분 간격 5회
        pending = main(pending)
        if not pending:
            break
        if i < RETRIES - 1:
            time.sleep(300)  # 5분 대기
