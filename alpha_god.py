import json
import time
import os
import ccxt
import pandas as pd
import requests
import re
from datetime import datetime
from flask import Flask
from threading import Thread

# --- FAKE WEB SERVER (KEEP-ALIVE HACK) ---
app = Flask(__name__)

@app.route('/')
def keep_alive():
    return "Alpha-God V83.0 is Alive and Running 24/7 on Cloud!"

def run_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)

def keep_alive_server():
    t = Thread(target=run_server)
    t.start()
# -----------------------------------------

class AlphaGodV83_AutoCompounder:
    def __init__(self):
        self.version = "V83.0 (Auto-Compounder & Ultimate AI Matrix)"
        self.binance = ccxt.binance({'enableRateLimit': True, 'options': {'defaultType': 'future'}})
        self.markets = self.binance.load_markets() 
        
        self.symbols_pool = ['SOL/USDT', 'ETH/USDT', 'XRP/USDT', 'DOGE/USDT', 'ADA/USDT', 'AVAX/USDT']
        self.btc_symbol = 'BTC/USDT'
        
        self.initial_balance = 12.00
        self.sol_budget = 9.60   
        self.meme_budget = 2.40  
        
        self.leverage = 20 
        self.trailing_gap = 0.012          
        
        self.daily_pnl = 0.0               
        self.last_pnl_reset_date = datetime.now().strftime("%Y-%m-%d")
        
        self.positions = {}       
        self.coin_ledger = {sym: {"buys": 0, "profit": 0.0, "loss": 0.0} for sym in self.symbols_pool}
        self.scanned_status = {}  
        self.logs = []
        
        self.state_file = "bot_state.json"
        self.load_state()
        
        self.G = '\033[92m'  
        self.R = '\033[91m'  
        self.Y = '\033[93m'  
        self.C = '\033[96m'  
        self.W = '\033[97m'  
        self.B = '\033[1m'   
        self.N = '\033[0m'   

    def load_state(self):
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r") as f:
                    data = json.load(f)
                    self.sol_budget = data.get("sol_budget", self.sol_budget)
                    self.positions = data.get("positions", {})
                    self.coin_ledger = data.get("coin_ledger", self.coin_ledger)
                    self.daily_pnl = data.get("daily_pnl", 0.0)
                    self.last_pnl_reset_date = data.get("last_pnl_reset_date", self.last_pnl_reset_date)
            except Exception:
                pass

    def save_state(self):
        data = {
            "sol_budget": self.sol_budget,
            "positions": self.positions,
            "coin_ledger": self.coin_ledger,
            "daily_pnl": self.daily_pnl,
            "last_pnl_reset_date": self.last_pnl_reset_date
        }
        with open(self.state_file, "w") as f:
            json.dump(data, f)

    def check_liquidity_sweep(self, df):
        try:
            past_df = df.iloc[-21:-1]
            highest_high = past_df['high'].max()
            lowest_low = past_df['low'].min()
            latest = df.iloc[-1]
            if latest['high'] > highest_high and latest['close'] < highest_high: return "BEARISH_SWEEP"
            if latest['low'] < lowest_low and latest['close'] > lowest_low: return "BULLISH_SWEEP"
            return "NO_SWEEP"
        except: return "NO_SWEEP"

    def match_candle_patterns(self, df):
        try:
            latest = df.iloc[-1]
            prev = df.iloc[-2]
            l_open, l_close = latest['open'], latest['close']
            p_open, p_close = prev['open'], prev['close']
            body_latest = abs(l_close - l_open)
            total_range = latest['high'] - latest['low']
            if total_range == 0: return "NONE"
            if p_close < p_open and l_close > l_open and l_close >= p_open and l_open <= p_close: return "BULL_ENGULFED"
            if p_close > p_open and l_close < l_open and l_close <= p_open and l_open >= p_close: return "BEAR_ENGULFED"
            lower_wick = min(l_open, l_close) - latest['low']
            upper_wick = latest['high'] - max(l_open, l_close)
            if lower_wick > (body_latest * 2) and upper_wick < (total_range * 0.2): return "HAMMER_ZONE"
            if upper_wick > (body_latest * 2) and lower_wick < (total_range * 0.2): return "SHOOTING_STAR"
            return "NONE"
        except: return "NONE"

    def fetch_indicators(self, df):
        try:
            avg_vol = df['volume'].rolling(20).mean().iloc[-2]
            current_vol = df['volume'].iloc[-1]
            vol_spike = current_vol > (avg_vol * 1.3)
            delta = df['close'].diff()
            gain = delta.clip(lower=0).rolling(14).mean()
            loss = -1 * delta.clip(upper=0).rolling(14).mean()
            rsi = 100 - (100 / (1 + (gain / loss)))
            return vol_spike, rsi.iloc[-1]
        except: return False, 50

    def check_btc_circuit_breaker(self):
        try:
            btc_ohlcv = self.binance.fetch_ohlcv(self.btc_symbol, '5m', limit=5)
            btc_df = pd.DataFrame(btc_ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            btc_drop = (btc_df['close'].iloc[-1] - btc_df['open'].iloc[-3]) / btc_df['open'].iloc[-3] * 100
            if btc_drop <= -1.0: return f"{self.R}{self.B}⚠️ TRIGGERED (CRASH){self.N}", True
            return f"{self.G}🛡️ SAFE (STABLE){self.N}", False
        except: return f"{self.Y}🔌 OFFLINE{self.N}", False

    def check_up_down_momentum(self, df):
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        if latest['close'] > latest['open'] and prev['close'] > prev['open']: return 1
        elif latest['close'] < latest['open'] and prev['close'] < prev['open']: return -1
        return 0

    def check_macro_trend(self, symbol):
        try:
            ohlcv = self.binance.fetch_ohlcv(symbol, '1h', limit=50)
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['sma_50'] = df['close'].rolling(50).mean()
            if df.iloc[-1]['close'] > df.iloc[-1]['sma_50']: return "BULLISH"
            return "BEARISH"
        except: return "NEUTRAL"

    def manage_active_positions(self, symbol, current_price, current_allocation):
        if symbol not in self.positions: return
        pos = self.positions[symbol]
        side = pos["side"]
        entry = pos["entry"]
        peak = pos.get("peak", entry)
        sl = pos["sl"]
        state_changed = False
        
        if side == "LONG":
            if current_price > peak:
                pos["peak"] = current_price
                new_sl = current_price * (1 - self.trailing_gap)
                if new_sl > sl: 
                    pos["sl"] = new_sl
                    state_changed = True
            if current_price <= pos["sl"]:
                pct_change = (pos["sl"] - entry) / entry
                trade_pnl = current_allocation * self.leverage * pct_change
                self.sol_budget += trade_pnl
                self.daily_pnl += trade_pnl 
                if trade_pnl >= 0: self.coin_ledger[symbol]["profit"] += trade_pnl
                else: self.coin_ledger[symbol]["loss"] += abs(trade_pnl)
                self.positions.pop(symbol)
                state_changed = True
                
        elif side == "SHORT":
            if current_price < peak:
                pos["peak"] = current_price
                new_sl = current_price * (1 + self.trailing_gap)
                if new_sl < sl: 
                    pos["sl"] = new_sl
                    state_changed = True
            if current_price >= pos["sl"]:
                pct_change = (entry - pos["sl"]) / entry
                trade_pnl = current_allocation * self.leverage * pct_change
                self.sol_budget += trade_pnl
                self.daily_pnl += trade_pnl 
                if trade_pnl >= 0: self.coin_ledger[symbol]["profit"] += trade_pnl
                else: self.coin_ledger[symbol]["loss"] += abs(trade_pnl)
                self.positions.pop(symbol)
                state_changed = True
                
        if state_changed: self.save_state()

    def run_radar_loop(self):
        while True:
            total_current = self.sol_budget + self.meme_budget
            current_allocation = total_current * 0.25      
            daily_profit_target = total_current * 0.15     
            daily_loss_limit = -(total_current * 0.10)     
            
            current_date = datetime.now().strftime("%Y-%m-%d")
            if current_date != self.last_pnl_reset_date:
                self.daily_pnl = 0.0
                self.last_pnl_reset_date = current_date
                self.save_state()
                
            breaker_txt, is_breaker_active = self.check_btc_circuit_breaker()
            is_circuit_locked = self.daily_pnl >= daily_profit_target or self.daily_pnl <= daily_loss_limit
            
            for sym in self.symbols_pool:
                try:
                    ohlcv = self.binance.fetch_ohlcv(sym, '5m', limit=100)
                    df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                    current_price = df.iloc[-1]['close']
                    
                    macro_trend = self.check_macro_trend(sym)
                    mom_score = self.check_up_down_momentum(df)
                    vol_spike, rsi = self.fetch_indicators(df)
                    pattern_name = self.match_candle_patterns(df)
                    sweep_status = self.check_liquidity_sweep(df)
                    
                    self.manage_active_positions(sym, current_price, current_allocation)
                    
                    total_score = 0.0
                    if macro_trend == "BULLISH": total_score += 2.0
                    elif macro_trend == "BEARISH": total_score -= 2.0
                    total_score += mom_score
                    if sweep_status == "BULLISH_SWEEP": total_score += 2.0
                    elif sweep_status == "BEARISH_SWEEP": total_score -= 2.0
                    if pattern_name in ["BULL_ENGULFED", "HAMMER_ZONE"]: total_score += 3.0
                    elif pattern_name in ["BEAR_ENGULFED", "SHOOTING_STAR"]: total_score -= 3.0
                    if rsi < 40: total_score += 1.5 
                    elif rsi > 60: total_score -= 1.5
                    if vol_spike:
                        if total_score > 0: total_score += 2.0
                        elif total_score < 0: total_score -= 2.0

                    if is_breaker_active or is_circuit_locked: signal = "HOLD"
                    else:
                        if total_score >= 5.5: signal = "LONG"
                        elif total_score <= -5.5: signal = "SHORT"
                        else: signal = "HOLD"
                            
                    self.scanned_status[sym] = {"price": current_price, "pattern": pattern_name, "score": total_score, "verdict": signal}
                    
                    if signal in ["LONG", "SHORT"] and sym not in self.positions and len(self.positions) < 2:
                        initial_sl = current_price * 0.988 if signal == "LONG" else current_price * 1.012 
                        self.positions[sym] = {
                            "side": signal, "entry": current_price, "peak": current_price, "sl": initial_sl
                        }
                        self.coin_ledger[sym]["buys"] += 1
                        self.save_state()
                except: pass
                time.sleep(1) 
            
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Alpha-God Engine Scanning... Circuit Locked: {is_circuit_locked} | BTC Guard: {breaker_txt}")
            time.sleep(10)

if __name__ == "__main__":
    keep_alive_server()
    bot = AlphaGodV83_AutoCompounder()
    bot.run_radar_loop()
      
