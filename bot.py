import os
import asyncio
import logging
import datetime
import yfinance as yf
from curl_cffi import requests as curl_requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)
from storage import StorageManager

# Load environment variables
load_dotenv()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID")

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Initialize Storage
storage = StorageManager()

class DummyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/plain')
        self.end_headers()
        self.wfile.write(b"Bot is running!")

def run_dummy_server(port):
    server = HTTPServer(('0.0.0.0', port), DummyHandler)
    server.serve_forever()

async def get_price(ticker_symbol: str) -> float:
    """Fetch the current price of a ticker using yfinance. Runs in a separate thread to prevent blocking."""
    def fetch():
        session = curl_requests.Session(verify=False, impersonate="chrome")
        ticker = yf.Ticker(ticker_symbol, session=session)
        df = ticker.history(period="1d")
        if df.empty:
            return None
        return float(df['Close'].iloc[-1])
    
    return await asyncio.to_thread(fetch)

async def get_ticker_info(ticker_symbol: str):
    """Fetch the full name and current price of a ticker."""
    def fetch():
        session = curl_requests.Session(verify=False, impersonate="chrome")
        ticker = yf.Ticker(ticker_symbol, session=session)
        df = ticker.history(period="1d")
        if df.empty:
            return None, None
        current_price = float(df['Close'].iloc[-1])
        try:
            # Use Yahoo's lightweight search API to avoid heavy rate limits
            url = f"https://query2.finance.yahoo.com/v1/finance/search?q={ticker_symbol}"
            response = session.get(url)
            data = response.json()
            quotes = data.get('quotes', [])
            if quotes and 'shortname' in quotes[0]:
                name = quotes[0]['shortname']
            elif quotes and 'longname' in quotes[0]:
                name = quotes[0]['longname']
            else:
                name = ticker_symbol
        except Exception:
            name = ticker_symbol
        return name, current_price
        
    return await asyncio.to_thread(fetch)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a message when the command /start is issued."""
    user = update.effective_user
    if ALLOWED_USER_ID and str(user.id) != str(ALLOWED_USER_ID):
        logger.warning(f"Unauthorized access attempt by User ID: {user.id} (@{user.username})")
        await update.message.reply_text(f"You are not authorized to use this bot. Your User ID is {user.id}.")
        return

    await update.message.reply_html(
        rf"Hi {user.mention_html()}! I'm your Stock Alert Bot. Use /help to see all available commands."
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a message when the command /help is issued."""
    user = update.effective_user
    if ALLOWED_USER_ID and str(user.id) != str(ALLOWED_USER_ID):
        return

    help_text = (
        "🤖 *Available Commands:*\n\n"
        "• `/add <ticker> <price> <above|below>` - Create a new price alert.\n"
        "  *Example:* `/add AAPL 150 above`\n"
        "• `/fetch <ticker>` - Get the full company name and current price of an asset.\n"
        "• `/list` - View an interactive menu of your active alerts grouped by asset.\n"
        "• `/delete` - Show an interactive menu to delete alerts. Includes a 'Delete All' option for specific assets.\n"
        "• `/help` - Show this message again."
    )
    await update.message.reply_text(help_text, parse_mode="Markdown")

async def add_alert(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Add a new stock alert."""
    user = update.effective_user
    if ALLOWED_USER_ID and str(user.id) != str(ALLOWED_USER_ID):
        return

    try:
        # Args: /add <ticker> <price> <condition>
        args = context.args
        if len(args) != 3:
            await update.message.reply_text("Usage: /add <ticker> <price> <above|below>\nExample: /add APC.DE 170 above")
            return

        ticker = args[0].upper()
        target_price = float(args[1])
        condition = args[2].lower()

        if condition not in ["above", "below"]:
            await update.message.reply_text("Condition must be either 'above' or 'below'.")
            return

        user_id = update.effective_user.id

        # Verify ticker exists
        msg = await update.message.reply_text(f"Checking ticker {ticker}...")
        current_price = await get_price(ticker)
        
        if current_price is None:
            await msg.edit_text(f"Could not fetch data for {ticker}. Please check the symbol.")
            return

        await storage.add_alert(user_id, ticker, target_price, condition)
        await msg.edit_text(f"✅ Alert added! You will be notified when {ticker} goes {condition} {target_price}.\nCurrent price is {current_price:.2f}.")

    except ValueError:
        await update.message.reply_text("Invalid price format. Please use a number (e.g., 150.50).")
    except Exception as e:
        logger.error(f"Error adding alert: {e}")
        await update.message.reply_text("An error occurred while adding the alert.")

async def fetch_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Fetch and display full name and price for a ticker."""
    user = update.effective_user
    if ALLOWED_USER_ID and str(user.id) != str(ALLOWED_USER_ID):
        return

    if len(context.args) != 1:
        await update.message.reply_text("Usage: `/fetch <ticker>`\nExample: `/fetch AAPL`", parse_mode="Markdown")
        return

    ticker = context.args[0].upper()
    msg = await update.message.reply_text(f"Fetching info for {ticker}...")

    try:
        name, price = await get_ticker_info(ticker)
        if price is None:
            await msg.edit_text(f"Could not fetch data for {ticker}. Please check the symbol.")
            return
            
        # Escape markdown characters in name just in case it contains underscores or asterisks
        safe_name = str(name).replace("_", "\\_").replace("*", "\\*").replace("`", "\\`").replace("[", "\\[")
        text = f"📈 *{safe_name}* (`{ticker}`)\nCurrent Price: *{price:.2f}*"
        await msg.edit_text(text, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Error fetching ticker info: {e}")
        try:
            await msg.edit_text(f"An error occurred: {e}")
        except:
            pass

def create_asset_keyboard(tickers, page=0, action_prefix="list"):
    ITEMS_PER_PAGE = 20
    total_pages = max(1, (len(tickers) + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
    if page >= total_pages:
        page = total_pages - 1
        
    current_tickers = tickers[page*ITEMS_PER_PAGE : (page+1)*ITEMS_PER_PAGE]
    
    keyboard = []
    row = []
    for ticker in current_tickers:
        row.append(InlineKeyboardButton(ticker, callback_data=f"{action_prefix}_asset_{ticker}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
        
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"{action_prefix}_page_{page-1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton("Next ➡️", callback_data=f"{action_prefix}_page_{page+1}"))
    if nav_row:
        keyboard.append(nav_row)
        
    return InlineKeyboardMarkup(keyboard), page, total_pages

def create_alerts_pagination(alerts_list, ticker, page=0, is_delete=False):
    ITEMS_PER_PAGE = 30
    total_pages = max(1, (len(alerts_list) + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
    if page >= total_pages:
        page = total_pages - 1
        
    current_alerts = alerts_list[page*ITEMS_PER_PAGE : (page+1)*ITEMS_PER_PAGE]
    
    keyboard = []
    if is_delete:
        for alert in current_alerts:
            button_text = f"❌ {alert['condition']} {alert['target_price']}"
            keyboard.append([InlineKeyboardButton(button_text, callback_data=f"del_{alert['id']}_{ticker}_{page}")])
            
        if len(alerts_list) > 1 and page == 0:
            keyboard.append([InlineKeyboardButton(f"🧨 Delete ALL {ticker} Alerts", callback_data=f"del_all_{ticker}")])
            
    prefix = "del" if is_delete else "list"
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"{prefix}_alpage_{ticker}_{page-1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton("Next ➡️", callback_data=f"{prefix}_alpage_{ticker}_{page+1}"))
    if nav_row:
        keyboard.append(nav_row)
        
    keyboard.append([InlineKeyboardButton("🔙 Back to Assets", callback_data=f"{prefix}_back")])
    return InlineKeyboardMarkup(keyboard), page, total_pages, current_alerts

async def list_alerts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """List all active alerts for the user."""
    user = update.effective_user
    if ALLOWED_USER_ID and str(user.id) != str(ALLOWED_USER_ID):
        return

    try:
        user_id = user.id
        alerts = await storage.list_user_alerts(user_id)

        if not alerts:
            await update.message.reply_text("You have no active alerts.")
            return

        # Group by unique tickers
        tickers = sorted(list(set(a['ticker'] for a in alerts)))
        reply_markup, page, total_pages = create_asset_keyboard(tickers, page=0, action_prefix="list")
        
        page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
        await update.message.reply_text(f"📊 *Select an asset to view its active alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")
            
    except Exception as e:
        logger.error(f"Error in list_alerts: {e}")
        await update.message.reply_text(f"An error occurred: {e}")

async def delete_alert_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show an inline keyboard to delete alerts."""
    user = update.effective_user
    if ALLOWED_USER_ID and str(user.id) != str(ALLOWED_USER_ID):
        return

    user_id = user.id
    alerts = await storage.list_user_alerts(user_id)

    if not alerts:
        await update.message.reply_text("You have no active alerts to delete.")
        return

    # Group by unique tickers
    tickers = sorted(list(set(a['ticker'] for a in alerts)))
    reply_markup, page, total_pages = create_asset_keyboard(tickers, page=0, action_prefix="del")
    
    page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
    await update.message.reply_text(f"🗑️ *Select an asset to manage its alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline keyboard button clicks."""
    query = update.callback_query
    await query.answer()

    data = query.data
    user_id = query.from_user.id

    if ALLOWED_USER_ID and str(user_id) != str(ALLOWED_USER_ID):
        return

    try:
        # Action: list_page_<page>
        if data.startswith("list_page_"):
            page = int(data.replace("list_page_", ""))
            alerts = await storage.list_user_alerts(user_id)
            if not alerts:
                await query.edit_message_text(text="You have no active alerts.")
                return
            tickers = sorted(list(set(a['ticker'] for a in alerts)))
            reply_markup, page, total_pages = create_asset_keyboard(tickers, page=page, action_prefix="list")
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"📊 *Select an asset to view its active alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

        # Action: list_back
        elif data == "list_back":
            alerts = await storage.list_user_alerts(user_id)
            if not alerts:
                await query.edit_message_text(text="You have no active alerts.")
                return
            tickers = sorted(list(set(a['ticker'] for a in alerts)))
            reply_markup, page, total_pages = create_asset_keyboard(tickers, page=0, action_prefix="list")
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"📊 *Select an asset to view its active alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

        # Action: list_asset_<ticker> OR list_alpage_<ticker>_<page>
        elif data.startswith("list_asset_") or data.startswith("list_alpage_"):
            if data.startswith("list_asset_"):
                ticker = data.replace("list_asset_", "")
                page = 0
            else:
                parts = data.split("_")
                ticker = parts[2]
                page = int(parts[3])
                
            alerts = await storage.list_user_alerts(user_id)
            asset_alerts = [a for a in alerts if a['ticker'] == ticker]
            
            if not asset_alerts:
                await query.edit_message_text(text=f"No active alerts found for {ticker}.")
                return
                
            reply_markup, page, total_pages, current_alerts = create_alerts_pagination(asset_alerts, ticker, page, is_delete=False)
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            text = f"📊 *Active Alerts for {ticker}{page_text}:*\n\n"
            for alert in current_alerts:
                text += f"• `{alert['ticker']}` {alert['condition']} {alert['target_price']}\n"
            
            await query.edit_message_text(text=text, reply_markup=reply_markup, parse_mode="Markdown")

        # Action: del_page_<page>
        elif data.startswith("del_page_"):
            page = int(data.replace("del_page_", ""))
            alerts = await storage.list_user_alerts(user_id)
            if not alerts:
                await query.edit_message_text(text="You have no active alerts to delete.")
                return
            tickers = sorted(list(set(a['ticker'] for a in alerts)))
            reply_markup, page, total_pages = create_asset_keyboard(tickers, page=page, action_prefix="del")
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"🗑️ *Select an asset to manage its alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

        # Action: del_back
        elif data == "del_back":
            alerts = await storage.list_user_alerts(user_id)
            if not alerts:
                await query.edit_message_text(text="You have no active alerts to delete.")
                return
            tickers = sorted(list(set(a['ticker'] for a in alerts)))
            reply_markup, page, total_pages = create_asset_keyboard(tickers, page=0, action_prefix="del")
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"🗑️ *Select an asset to manage its alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

        # Action: del_asset_<ticker> OR del_alpage_<ticker>_<page>
        elif data.startswith("del_asset_") or data.startswith("del_alpage_"):
            if data.startswith("del_asset_"):
                ticker = data.replace("del_asset_", "")
                page = 0
            else:
                parts = data.split("_")
                ticker = parts[2]
                page = int(parts[3])
                
            alerts = await storage.list_user_alerts(user_id)
            asset_alerts = [a for a in alerts if a['ticker'] == ticker]
            
            if not asset_alerts:
                await query.edit_message_text(text=f"No alerts to delete for {ticker}.")
                return

            reply_markup, page, total_pages, current_alerts = create_alerts_pagination(asset_alerts, ticker, page, is_delete=True)
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"🗑️ *Select an alert for {ticker} to delete{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

        # Action: del_all_<ticker>
        elif data.startswith("del_all_"):
            ticker = data.replace("del_all_", "")
            await storage.delete_alerts_by_ticker(ticker, user_id=user_id)
            
            # Return to main asset menu
            alerts = await storage.list_user_alerts(user_id)
            if not alerts:
                await query.edit_message_text(text=f"✅ All {ticker} alerts deleted.\n\nYou have no active alerts left.")
                return
            
            tickers = sorted(list(set(a['ticker'] for a in alerts)))
            reply_markup, page, total_pages = create_asset_keyboard(tickers, page=0, action_prefix="del")
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"✅ All {ticker} alerts deleted.\n\n🗑️ *Select an asset to manage its alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

        # Action: del_<id>_<ticker>_<page>
        elif data.startswith("del_") and len(data.split("_")) >= 4 and data.split("_")[1].isdigit():
            parts = data.split("_")
            alert_id = int(parts[1])
            ticker = parts[2]
            page = int(parts[3])
            
            await storage.delete_alert(alert_id, user_id=user_id)
            
            # Refresh the list for this ticker
            alerts = await storage.list_user_alerts(user_id)
            asset_alerts = [a for a in alerts if a['ticker'] == ticker]
            
            if not asset_alerts:
                if not alerts:
                    await query.edit_message_text(text="All alerts have been deleted.")
                    return
                # Return to main asset menu
                tickers = sorted(list(set(a['ticker'] for a in alerts)))
                reply_markup, main_page, total_main_pages = create_asset_keyboard(tickers, page=0, action_prefix="del")
                page_text = f" (Page {main_page+1}/{total_main_pages})" if total_main_pages > 1 else ""
                await query.edit_message_text(text=f"🗑️ *Select an asset to manage its alerts{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")
                return

            reply_markup, page, total_pages, current_alerts = create_alerts_pagination(asset_alerts, ticker, page, is_delete=True)
            page_text = f" (Page {page+1}/{total_pages})" if total_pages > 1 else ""
            await query.edit_message_text(text=f"✅ Alert deleted.\n\n🗑️ *Select another alert for {ticker} to delete{page_text}:*", reply_markup=reply_markup, parse_mode="Markdown")

    except Exception as e:
        logger.error(f"Error handling button callback: {e}")
        try:
            await query.edit_message_text(text="An error occurred while processing your request.")
        except:
            pass

def is_global_trading_week() -> bool:
    """
    Checks if the current UTC time falls within the global trading week:
    Sunday 21:00 UTC (Tokyo/Australia opening) to Saturday 02:00 UTC (US post-market close).
    """
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    day = now_utc.weekday()
    hour = now_utc.hour
    
    # Sunday after 21:00 UTC
    if day == 6 and hour >= 21:
        return True
    # Saturday before 02:00 UTC
    if day == 5 and hour < 2:
        return True
    # Monday to Friday
    if 0 <= day <= 4:
        return True
        
    return False

async def check_prices_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Background job to check prices for all active alerts."""
    if not is_global_trading_week():
        logger.info("Skipping background price check: global trading week is closed (weekend).")
        return

    alerts = await storage.get_all_alerts()
    if not alerts:
        return

    logger.info(f"Checking prices for {len(alerts)} alerts.")

    for alert in alerts:
        alert_id = alert['id']
        user_id = alert['user_id']
        ticker = alert['ticker']
        target_price = alert['target_price']
        condition = alert['condition']
        fail_count = alert['fail_count']

        try:
            current_price = await get_price(ticker)
            
            if current_price is None:
                raise ValueError("Price returned None")

            # Reset fail count on success
            if fail_count > 0:
                await storage.update_fail_count(alert_id, 0)

            condition_met = False
            if condition == 'above' and current_price >= target_price:
                condition_met = True
            elif condition == 'below' and current_price <= target_price:
                condition_met = True

            if condition_met:
                message = f"🚨 *PRICE ALERT* 🚨\n\n`{ticker}` is now *{current_price:.2f}*, which is {condition} your target of {target_price}!"
                try:
                    await context.bot.send_message(chat_id=user_id, text=message, parse_mode="Markdown")
                    # Delete alert after triggering
                    await storage.delete_alert(alert_id)
                    logger.info(f"Alert {alert_id} triggered and deleted.")
                except Exception as e:
                    logger.error(f"Failed to send message to {user_id}: {e}")

        except Exception as e:
            logger.error(f"Failed to check price for {ticker}: {e}")
            new_fail_count = fail_count + 1
            await storage.update_fail_count(alert_id, new_fail_count)
            
            if new_fail_count == 3:
                try:
                    await context.bot.send_message(
                        chat_id=user_id, 
                        text=f"⚠️ Warning: Failed to fetch price data for `{ticker}` 3 times consecutively. The ticker might be invalid or Yahoo Finance might be blocking requests.",
                        parse_mode="Markdown"
                    )
                except Exception as send_err:
                    logger.error(f"Failed to send warning to {user_id}: {send_err}")

def main() -> None:
    """Start the bot."""
    if not TELEGRAM_BOT_TOKEN:
        logger.error("No TELEGRAM_BOT_TOKEN found in environment variables.")
        return

    # Create the Application
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    # Add handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("add", add_alert))
    application.add_handler(CommandHandler("fetch", fetch_command))
    application.add_handler(CommandHandler("list", list_alerts))
    application.add_handler(CommandHandler("delete", delete_alert_command))
    application.add_handler(CallbackQueryHandler(button_callback))

    # Add the background job to check prices every 5 minutes (300 seconds)
    job_queue = application.job_queue
    job_queue.run_repeating(check_prices_job, interval=300, first=10)

    # Simple HTTP server to keep the bot alive on cloud platforms like Render
    # Some platforms require a web server to bind to a port
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=run_dummy_server, args=(port,), daemon=True).start()
    
    # Run the bot
    logger.info(f"Starting bot in polling mode... (Dummy web server running on port {port})")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
