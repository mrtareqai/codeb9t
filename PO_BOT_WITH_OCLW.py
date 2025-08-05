import base64
import json
import random
import time
from datetime import datetime, timedelta
import numpy as np
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from driver import companies, get_driver

# Configuration constants
LENGTH_STACK_MIN = 460
LENGTH_STACK_MAX = 1000  # max history length
PERIOD = 0  # will be set when history is taken
STACK = {}  # {timestamp: value}
ACTIONS = {}  # {datetime: value} when an action was made
MAX_ACTIONS = 1
ACTIONS_SECONDS = 10  # how long an action stays valid
OHLC = {}  # لتخزين بيانات الشموع
OHLC_PERIOD = 1  # ثانية واحدة لكل شمعة
LAST_REFRESH = datetime.now()
CURRENCY = None
CURRENCY_CHANGE = False
CURRENCY_CHANGE_DATE = datetime.now()
HISTORY_TAKEN = False
CLOSED_TRADES_LENGTH = 3
MODEL = None
SCALER = None
PREVIOUS = 1200
MAX_DEPOSIT = 0
MIN_DEPOSIT = 0
INIT_DEPOSIT = None
NUMBERS = {
    '0': '11', '1': '7', '2': '8', '3': '9', '4': '4',
    '5': '5', '6': '6', '7': '1', '8': '2', '9': '3',
}
IS_AMOUNT_SET = True
AMOUNTS = []  # martingale sequence
EARNINGS = 15  # euros target
MARTINGALE_COEFFICIENT = 2.0

driver = get_driver()

def load_web_driver():
    """
    Open trading page and enter daily contest.
    """
    url = (
        'https://u.shortink.io/cabinet/demo-quick-high-low'
        '?utm_campaign=806509&utm_source=affiliate&utm_medium=sr'
        '&a=ovlztqbPkiBiOt&ac=github'
    )
    driver.get(url)
    handle_daily_contest()


def handle_daily_contest():
    """
    Dynamically find and enter the daily tournament, click Continue if available.
    """
    try:
        contest_link = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((
                By.XPATH,
                '//a[contains(@href, "/tournament/day_off/")]'
            ))
        )
        contest_url = contest_link.get_attribute('href')
        print(f"تم العثور على رابط المسابقة: {contest_url}")
        driver.get(contest_url)
        try:
            continue_button = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((
                    By.XPATH,
                    '//a[contains(text(), "استمرار") or contains(text(), "Continue")]'
                ))
            )
            continue_button.click()
            print("تم النقر على زر الاستمرار")
        except Exception:
            print("لم يظهر زر الاستمرار")
    except Exception as e:
        print(f"فشل في الدخول إلى المسابقة: {e}")


def change_currency():
    current_symbol = driver.find_element(By.CLASS_NAME, 'current-symbol')
    current_symbol.click()
    currencies = driver.find_elements(By.XPATH, "//li[contains(., '92%')]")
    if currencies:
        while True:
            currency = random.choice(currencies)
            if CURRENCY not in currency.text:
                break
        currency.click()



def do_action(signal):
    global ACTIONS, IS_AMOUNT_SET

    # 1. Get the last price from STACK, or bail out if empty
    try:
        last_value = list(STACK.values())[-1]
    except (IndexError, KeyError):
        return

    # 2. Prune stale entries older than 1 second for faster analysis
    cutoff = datetime.now() - timedelta(seconds=1)
    ACTIONS = {dt: val for dt, val in ACTIONS.items() if dt >= cutoff}

    # 3. Calculate the standard deviation of the last 5 values for volatility
    if len(ACTIONS) >= 5:  # Ensure we have at least 5 values
        recent_values = list(ACTIONS.values())[-5:]  # Use the last 5 values for volatility
        std_dev = np.std(recent_values)
        mean = np.mean(recent_values)
        
        # Define thresholds based on standard deviation
        upper_threshold = mean + std_dev
        lower_threshold = mean - std_dev

        # 4. If price is above upper threshold, consider selling; if below lower threshold, consider buying
        if signal == 'call' and last_value < lower_threshold:
            return  # Don't act if price is too low (potential buy opportunity missed)
        if signal == 'put' and last_value > upper_threshold:
            return  # Don't act if price is too high (potential sell opportunity missed)

    # 5. Execute the trade based on signal
    try:
        now = datetime.now()
        print(f"{now} {signal.upper()} {CURRENCY}, last value: {last_value}")
        btn = driver.find_element(By.CLASS_NAME, f'btn-{signal}')
        btn.click()

        # Record this action and reset amount flag
        ACTIONS[now] = last_value
        IS_AMOUNT_SET = False

    except Exception as e:
        print(f"Error in do_action: {e}")

        


def hand_delay():
    time.sleep(random.choice([0.2, 0.3, 0.4, 0.5, 0.6]))


def get_amounts(amount):
    amounts = []
    try:
        if not isinstance(amount, (int, float)) or amount <= 0:
            print(f"قيمة الإيداع غير صالحة: {amount}. يتم استخدام القيمة الافتراضية 1.")
            return [1]
        while amount > 1:
            amount = int(amount / MARTINGALE_COEFFICIENT)
            amounts.insert(0, amount)
        if not amounts:
            amounts = [1]
        amounts = [max(a, 1) for a in amounts]  # تجنب الأرقام ≤ 0
        print(f'Martingale stack: {amounts}, init deposit: {INIT_DEPOSIT}')
        return amounts
    except Exception as e:
        print(f"خطأ في حساب المبالغ: {e}")
        return [1]


def get_deposit_value(elem):
    return float(elem.text.replace(',', ''))


def manage_closed_trades(deposit):
    try:
        closed_tab = driver.find_element(By.CSS_SELECTOR, '#bar-chart li:nth-child(2) a')
        if 'active' not in closed_tab.find_element(By.XPATH, '..').get_attribute('class'):
            closed_tab.click()
    except:
        pass
    closed = driver.find_elements(By.CLASS_NAME, 'deals-list__item')
    if not closed:
        return
    last = closed[0].text.split('\n')
    field = driver.find_element(By.CSS_SELECTOR, 'input[type=text]')
    val_str = field.get_attribute('value').replace(',', '').strip()
    # handle empty or invalid
    if not val_str:
        print("تحذير: قيمة المبلغ فارغة.")
        amount_value = 1
    else:
        try:
            amount_value = int(val_str)
        except ValueError as ve:
            print(f"خطأ في تحويل المبلغ إلى رقم: {ve}. يتم تعيين القيمة إلى 1.")
            amount_value = 1
    base = '#modal-root div.virtual-keyboard div:nth-child({}) div'
    # win condition (index 4)
    if last[4] not in ('$0', '$\u202f0'):
        if amount_value > 1:
            field.click(); hand_delay()
            driver.find_element(By.CSS_SELECTOR, base.format(NUMBERS['1'])).click()
            global AMOUNTS; AMOUNTS = get_amounts(get_deposit_value(deposit))
    # lose condition (index 3)
    elif last[3] in ('$0', '$\u202f0'):
        field.click(); time.sleep(random.choice([0.6,0.7,0.8,0.9,1.0,1.1]))
        if amount_value in AMOUNTS and AMOUNTS.index(amount_value)+1 < len(AMOUNTS):
            nxt = AMOUNTS[AMOUNTS.index(amount_value)+1]
            for d in str(nxt): driver.find_element(By.CSS_SELECTOR, base.format(NUMBERS[d])).click(); hand_delay()
        else:
            driver.find_element(By.CSS_SELECTOR, base.format(NUMBERS['1'])).click(); hand_delay()
    closed_tab.find_element(By.XPATH, '..').click()

def update_ohlc(timestamp, value):
    """
    يجمع القيم في هيكل OHLC لكل ثانية.
    """
    period_start = timestamp - (timestamp % OHLC_PERIOD)
    candle = OHLC.get(period_start)
    if candle:
        candle['high'] = max(candle['high'], value)
        candle['low'] = min(candle['low'], value)
        candle['close'] = value
    else:
        OHLC[period_start] = {
            'open': value,
            'high': value,
            'low': value,
            'close': value
        }

    if len(OHLC) > 1000:
        oldest = min(OHLC)
        del OHLC[oldest]

def check_values():
    """
    استراتيجية بسيطة: إذا الشمعة الأخيرة كانت صاعدة وقبلها أيضًا صاعدة → Call
                       إذا الشمعة الأخيرة كانت هابطة وقبلها أيضًا هابطة → Put
    """
    try:
        deposit = driver.find_element(By.CSS_SELECTOR,
            'body > div.wrapper > div.wrapper__top > header .balance-info-block__balance > span'
        )
    except:
        return

    global IS_AMOUNT_SET, AMOUNTS, INIT_DEPOSIT

    if not INIT_DEPOSIT:
        INIT_DEPOSIT = get_deposit_value(deposit)
    if not AMOUNTS:
        AMOUNTS = get_amounts(INIT_DEPOSIT)
    if not IS_AMOUNT_SET:
        manage_closed_trades(deposit)
        IS_AMOUNT_SET = True

    # لا تنفذ كل مرة، انتظر توقيت مناسب (كل 5 ثوانٍ مثلًا)
    if datetime.now().second % 5 != 0:
        return

    sorted_ohlc = sorted(OHLC.items())[-3:]  # آخر 3 شموع

    if len(sorted_ohlc) < 3:
        return

    # شموع على التوالي
    _, candle1 = sorted_ohlc[-3]
    _, candle2 = sorted_ohlc[-2]
    _, candle3 = sorted_ohlc[-1]

    def is_bullish(c): return c['close'] > c['open']
    def is_bearish(c): return c['close'] < c['open']

    if is_bullish(candle2) and is_bullish(candle3):
        do_action('call')
    elif is_bearish(candle2) and is_bearish(candle3):
        do_action('put')



def websocket_log(stack):
    """
    يتعامل مع WebSocket:
    - يتابع تغيّر العملة
    - يحلل البيانات القادمة
    - يحدث STACK
    - يحدث OHLC
    - يشغّل الاستراتيجية بناءً على الشمعة
    """
    global CURRENCY, CURRENCY_CHANGE, CURRENCY_CHANGE_DATE, HISTORY_TAKEN
    global PERIOD, ACTIONS_SECONDS, INIT_DEPOSIT, MODEL

    # احصل على الرمز الحالي للعملة من واجهة الموقع
    current_symbol = CURRENCY
    try:
        elem = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, 'current-symbol'))
        )
        current_symbol = elem.text
    except:
        current_symbol = "Unknown"

    # إذا تغيّرت العملة قم بإعادة التهيئة
    if current_symbol != CURRENCY:
        CURRENCY = current_symbol
        CURRENCY_CHANGE = True
        CURRENCY_CHANGE_DATE = datetime.now()

    if CURRENCY_CHANGE and CURRENCY_CHANGE_DATE < datetime.now() - timedelta(seconds=5):
        stack.clear()
        HISTORY_TAKEN = False
        driver.refresh()
        CURRENCY_CHANGE = False
        MODEL = None
        INIT_DEPOSIT = None

    # حلل كل رسالة WebSocket
    for ws in driver.get_log('performance'):
        msg = json.loads(ws['message'])['message']
        resp = msg.get('params', {}).get('response', {})

        if resp.get('opcode') == 2 and not CURRENCY_CHANGE:
            # فك تشفير البيانات القادمة
            data = json.loads(base64.b64decode(resp['payloadData']).decode())

            # إذا أول مرة نستقبل التاريخ — خزّنه كله
            if not HISTORY_TAKEN and 'history' in data:
                PERIOD = data['period']
                ACTIONS_SECONDS = PERIOD - 1
                stack = {int(d[0]): d[1] for d in data['history']}
                HISTORY_TAKEN = True
                print(f"History taken: asset={data['asset']}, period={PERIOD}, len={len(stack)})")

            # احصل على بيانات السعر اللحظي
            try:
                symbol, timestamp, value = data[0]
            except:
                continue

            # تأكد من تطابق الرمز
            clean = current_symbol.replace('/', '').replace(' ', '')
            if clean.lower() != symbol.replace('_', '').lower() and companies.get(current_symbol) != symbol:
                continue

            # إذا STACK ممتلئ — احذف الأقدم
            if len(stack) >= LENGTH_STACK_MAX:
                stack.pop(next(iter(stack)))

            # أضف السعر الجديد إلى STACK
            if int(timestamp) not in stack:
                stack[int(timestamp)] = value

            # 🔥 تحديث OHLC في كل tick
            update_ohlc(int(timestamp), value)

            # 🔥 نفّذ الاستراتيجية فورًا بناءً على الشمعة
            check_values()

    return stack


if __name__ == '__main__':
    load_web_driver()
    while True:
        try:
            STACK = websocket_log(STACK)
        except Exception as e:
            print(f"خطأ غير متوقع: {e}")
            driver.refresh()
            time.sleep(10)
