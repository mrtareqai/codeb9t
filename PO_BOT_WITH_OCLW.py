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
LENGTH_STACK_MAX = 1000  # max history length
PERIOD = 0  # will be set when history is taken
STACK = {}  # {timestamp: value}
ACTIONS = {}  # {datetime: value} when an action was made
ACTIONS_SECONDS = 10  # how long an action stays valid
OHLC_M1 = {}  # To store 1-minute OHLC candle data
OHLC_M5 = {}  # To store 5-minute OHLC candle data
LAST_REFRESH = datetime.now()
CURRENCY = None
CURRENCY_CHANGE = False
CURRENCY_CHANGE_DATE = datetime.now()
HISTORY_TAKEN = False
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
        print(f"Contest link found: {contest_url}")
        driver.get(contest_url)
        try:
            continue_button = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((
                    By.XPATH,
                    '//a[contains(text(), "استمرار") or contains(text(), "Continue")]'
                ))
            )
            continue_button.click()
            print("Clicked the continue button.")
        except Exception:
            print("Continue button did not appear.")
    except Exception as e:
        print(f"Failed to enter contest: {e}")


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


def calculate_sma(ohlc_data, period=20):
    """
    Calculates the Simple Moving Average for a given period.
    """
    sorted_candles = sorted(ohlc_data.items())
    if len(sorted_candles) < period:
        return None

    closes = [candle['close'] for _, candle in sorted_candles[-period:]]
    return sum(closes) / period


def get_m5_trend(ohlc_m5, period=20):
    """
    Determines the overall trend based on the 5-minute (M5) timeframe.
    """
    if len(ohlc_m5) < period + 1:
        return "Ranging"  # Not enough data

    sorted_candles = sorted(ohlc_m5.items())

    # Calculate SMA for the most recent `period` candles
    closes_current = [c['close'] for _, c in sorted_candles[-period:]]
    sma_current = sum(closes_current) / period

    # Calculate SMA for the previous `period` candles (shifted by 1)
    closes_previous = [c['close'] for _, c in sorted_candles[-(period + 1):-1]]
    sma_previous = sum(closes_previous) / period

    last_close = sorted_candles[-1][1]['close']

    if last_close > sma_current and sma_current > sma_previous:
        return "Uptrend"
    elif last_close < sma_current and sma_current < sma_previous:
        return "Downtrend"
    else:
        return "Ranging"


def calculate_bollinger_bands(ohlc_data, period=20, std_dev_multiplier=2):
    """
    Calculates Bollinger Bands.
    """
    sorted_candles = sorted(ohlc_data.items())
    if len(sorted_candles) < period:
        return None, None, None  # Not enough data

    closes = [candle['close'] for _, candle in sorted_candles[-period:]]
    sma = sum(closes) / period
    std_dev = np.std(closes)

    upper_band = sma + (std_dev * std_dev_multiplier)
    lower_band = sma - (std_dev * std_dev_multiplier)

    return sma, upper_band, lower_band


def get_m1_bollinger_bands(ohlc_m1, period=20):
    """
    Calculates and returns the Bollinger Bands for the M1 timeframe.
    """
    sma, upper_band, lower_band = calculate_bollinger_bands(ohlc_m1, period)
    return sma, upper_band, lower_band


def strategy_ranging(ohlc_m1, lower_band, upper_band):
    """
    Executes a trading strategy for a ranging market.
    Waits for a touch of a band, then a confirmation candle reversing from the band.
    """
    sorted_candles = sorted(ohlc_m1.items())
    if len(sorted_candles) < 2:
        return

    _, prev_candle = sorted_candles[-2]
    _, last_candle = sorted_candles[-1]

    # Look for a call signal (rejection from lower band)
    is_bullish_rejection = prev_candle['low'] <= lower_band and last_candle['close'] > last_candle['open']
    if is_bullish_rejection:
        print("Ranging strategy: Rejection from lower band. Placing CALL.")
        do_action('call')

    # Look for a put signal (rejection from upper band)
    is_bearish_rejection = prev_candle['high'] >= upper_band and last_candle['close'] < last_candle['open']
    if is_bearish_rejection:
        print("Ranging strategy: Rejection from upper band. Placing PUT.")
        do_action('put')


def strategy_uptrend(ohlc_m1, middle_band):
    """
    Executes a trading strategy for an uptrending market.
    Waits for a pullback to the middle band, then a bullish confirmation candle.
    """
    sorted_candles = sorted(ohlc_m1.items())
    if len(sorted_candles) < 2:
        return

    _, prev_candle = sorted_candles[-2]
    _, last_candle = sorted_candles[-1]

    is_bullish = last_candle['close'] > last_candle['open']
    pulled_back = prev_candle['low'] <= middle_band

    if pulled_back and is_bullish:
        print("Uptrend strategy: Pullback and bullish confirmation. Placing CALL.")
        do_action('call')


def strategy_downtrend(ohlc_m1, middle_band):
    """
    Executes a trading strategy for a downtrending market.
    Waits for a rally to the middle band, then a bearish confirmation candle.
    """
    sorted_candles = sorted(ohlc_m1.items())
    if len(sorted_candles) < 2:
        return

    _, prev_candle = sorted_candles[-2]
    _, last_candle = sorted_candles[-1]

    is_bearish = last_candle['close'] < last_candle['open']
    rallied = prev_candle['high'] >= middle_band

    if rallied and is_bearish:
        print("Downtrend strategy: Rally and bearish confirmation. Placing PUT.")
        do_action('put')


def hand_delay():
    time.sleep(random.choice([0.2, 0.3, 0.4, 0.5, 0.6]))


def get_amounts(amount):
    amounts = []
    try:
        if not isinstance(amount, (int, float)) or amount <= 0:
            print(f"Invalid deposit value: {amount}. Using default value of 1.")
            return [1]
        while amount > 1:
            amount = int(amount / MARTINGALE_COEFFICIENT)
            amounts.insert(0, amount)
        if not amounts:
            amounts = [1]
        amounts = [max(a, 1) for a in amounts]  # Avoid numbers <= 0
        print(f'Martingale stack: {amounts}, init deposit: {INIT_DEPOSIT}')
        return amounts
    except Exception as e:
        print(f"Error calculating amounts: {e}")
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
        print("Warning: Amount value is empty.")
        amount_value = 1
    else:
        try:
            amount_value = int(val_str)
        except ValueError as ve:
            print(f"Error converting amount to number: {ve}. Setting value to 1.")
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

def update_candles(timestamp, value):
    """
    Aggregates tick data into M1 and M5 OHLC candles.
    """
    # Update M1 candles
    m1_period_start = timestamp - (timestamp % 60)
    candle_m1 = OHLC_M1.get(m1_period_start)
    if candle_m1:
        candle_m1['high'] = max(candle_m1['high'], value)
        candle_m1['low'] = min(candle_m1['low'], value)
        candle_m1['close'] = value
    else:
        OHLC_M1[m1_period_start] = {'open': value, 'high': value, 'low': value, 'close': value}

    # Update M5 candles
    m5_period_start = timestamp - (timestamp % 300)
    candle_m5 = OHLC_M5.get(m5_period_start)
    if candle_m5:
        candle_m5['high'] = max(candle_m5['high'], value)
        candle_m5['low'] = min(candle_m5['low'], value)
        candle_m5['close'] = value
    else:
        OHLC_M5[m5_period_start] = {'open': value, 'high': value, 'low': value, 'close': value}

    # Prune old candles to manage memory
    if len(OHLC_M1) > 200:  # Keep last 200 M1 candles
        oldest_m1 = min(OHLC_M1)
        del OHLC_M1[oldest_m1]
    if len(OHLC_M5) > 200:  # Keep last 200 M5 candles
        oldest_m5 = min(OHLC_M5)
        del OHLC_M5[oldest_m5]

def check_values():
    """
    Main trading logic function. It analyzes the market and executes trades.
    """
    # Only trade at the start of a new minute (e.g., first 5 seconds)
    if datetime.now().second > 5:
        return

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

    # 1. Get M5 Trend
    m5_trend = get_m5_trend(OHLC_M5)

    # 2. Get M1 Bollinger Bands
    m1_sma, m1_upper_band, m1_lower_band = get_m1_bollinger_bands(OHLC_M1)

    if m1_sma is None:
        print("Not enough M1 data to calculate Bollinger Bands. Waiting...")
        return

    print(f"M5 Trend: {m5_trend}")

    # 3. Execute strategy based on M5 trend
    if m5_trend == "Uptrend":
        # In an uptrend, we only look for buying opportunities.
        # The trend-following strategy is to buy on dips with confirmation.
        strategy_uptrend(OHLC_M1, m1_sma)
    elif m5_trend == "Downtrend":
        # In a downtrend, we only look for selling opportunities.
        # The trend-following strategy is to sell on rallies with confirmation.
        strategy_downtrend(OHLC_M1, m1_sma)
    elif m5_trend == "Ranging":
        # In a ranging market, we use the Bollinger Bands to find reversal points.
        strategy_ranging(OHLC_M1, m1_lower_band, m1_upper_band)



def websocket_log(stack):
    """
    Handles WebSocket communication:
    - Monitors currency changes.
    - Analyzes incoming data.
    - Updates the STACK and OHLC data.
    - Triggers the trading strategy based on the candles.
    """
    global CURRENCY, CURRENCY_CHANGE, CURRENCY_CHANGE_DATE, HISTORY_TAKEN
    global PERIOD, ACTIONS_SECONDS, INIT_DEPOSIT, MODEL

    # Get the current currency symbol from the page
    current_symbol = CURRENCY
    try:
        elem = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, 'current-symbol'))
        )
        current_symbol = elem.text
    except:
        current_symbol = "Unknown"

    # If the currency has changed, reset everything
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

    # Analyze every WebSocket message
    for ws in driver.get_log('performance'):
        msg = json.loads(ws['message'])['message']
        resp = msg.get('params', {}).get('response', {})

        if resp.get('opcode') == 2 and not CURRENCY_CHANGE:
            # Decode the incoming data
            data = json.loads(base64.b64decode(resp['payloadData']).decode())

            # If it's the first time we receive history, store it all
            if not HISTORY_TAKEN and 'history' in data:
                PERIOD = data['period']
                ACTIONS_SECONDS = PERIOD - 1
                stack = {int(d[0]): d[1] for d in data['history']}

                # Pre-fill OHLC data from history
                print("Pre-filling OHLC data from history...")
                for d in data['history']:
                    update_candles(int(d[0]), d[1])
                print("OHLC data pre-filled.")

                HISTORY_TAKEN = True
                print(f"History taken: asset={data['asset']}, period={PERIOD}, len={len(stack)})")

            # Get the real-time price data
            try:
                symbol, timestamp, value = data[0]
            except:
                continue

            # Ensure the symbol matches
            clean = current_symbol.replace('/', '').replace(' ', '')
            if clean.lower() != symbol.replace('_', '').lower() and companies.get(current_symbol) != symbol:
                continue

            # If STACK is full, remove the oldest entry
            if len(stack) >= LENGTH_STACK_MAX:
                stack.pop(next(iter(stack)))

            # Add the new price to the STACK
            if int(timestamp) not in stack:
                stack[int(timestamp)] = value

            # Update OHLC data with every new tick
            update_candles(int(timestamp), value)

            # Execute the trading strategy
            check_values()

    return stack


if __name__ == '__main__':
    load_web_driver()
    while True:
        try:
            STACK = websocket_log(STACK)
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
            driver.refresh()
            time.sleep(10)
