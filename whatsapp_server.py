from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import uvicorn
from typing import Dict, Optional, List
import os
import asyncio
from concurrent.futures import ThreadPoolExecutor
import uuid
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import time
from datetime import datetime

app = FastAPI(title="WhatsApp Message Server")

# Global state
driver = None
message_queue = asyncio.Queue()
processing_lock = asyncio.Lock()
is_processing = False

# Batch tracking
batches = {}  # batch_id -> {total, completed, failed, results, status}

class WhatsAppMessage(BaseModel):
    number: str = Field(..., description="Phone number with country code (e.g., 447520655050 without +)")
    text: str = Field(..., description="Message text to send")

class MessageResponse(BaseModel):
    status: str
    message: str
    queue_position: Optional[int] = None
    error_code: Optional[str] = None

class BulkMessageRequest(BaseModel):
    messages: List[WhatsAppMessage] = Field(..., description="List of messages to send")

class BulkMessageResponse(BaseModel):
    batch_id: str
    total_messages: int
    status: str
    message: str

def log(message: str):
    """Log with timestamp"""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")

def init_driver():
    """Initialize Chrome driver for WhatsApp Web"""
    global driver

    if driver is not None:
        return driver

    chrome_options = Options()
    chrome_options.binary_location = '/usr/bin/google-chrome-stable'
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--disable-software-rasterizer')
    chrome_options.add_argument('--disable-extensions')
    chrome_options.add_argument('--user-data-dir=/home/astex/.config/whatsapp-chrome')
    chrome_options.add_argument('--remote-debugging-port=9222')

    # Set display for headless operation
    os.environ['DISPLAY'] = ':99'

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options
    )

    # Open WhatsApp Web
    driver.get("https://web.whatsapp.com")
    log("Please scan QR code if not already logged in")

    return driver

def reset_to_main_page():
    """Reset WhatsApp to main page, close any open modals"""
    global driver
    try:
        # Press ESC multiple times to close any modals/dialogs
        for _ in range(3):
            driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.ESCAPE)
            time.sleep(0.2)

        # Clear search box if exists
        try:
            search_box = driver.find_element(By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]')
            search_box.click()
            time.sleep(0.1)
            search_box.send_keys(Keys.CONTROL + "a")
            search_box.send_keys(Keys.BACKSPACE)
            time.sleep(0.2)
        except:
            pass

        log("Reset to main page")
    except Exception as e:
        log(f"Warning: Could not reset to main page: {e}")

def check_number_valid(number: str) -> bool:
    """Check if phone number exists on WhatsApp"""
    global driver
    try:
        # Look for "invalid number" or "no results" messages
        invalid_indicators = [
            '//span[contains(text(), "Phone number shared via url is invalid")]',
            '//div[contains(text(), "No results found")]',
            '//div[contains(text(), "No chats, contacts or messages found")]'
        ]

        for xpath in invalid_indicators:
            try:
                element = driver.find_element(By.XPATH, xpath)
                if element.is_displayed():
                    log(f"✗ Invalid number: {number}")
                    return False
            except NoSuchElementException:
                continue

        # Check if message box appeared (means valid number)
        try:
            WebDriverWait(driver, 3).until(
                EC.presence_of_element_located((By.XPATH, '//div[@contenteditable="true"][@data-tab="10"]'))
            )
            log(f"✓ Valid number: {number}")
            return True
        except TimeoutException:
            log(f"✗ Could not open chat for: {number}")
            return False

    except Exception as e:
        log(f"Warning: Could not validate number: {e}")
        return True  # Assume valid if we can't check

def verify_message_sent() -> bool:
    """Verify message was actually sent (check for sent indicator)"""
    global driver
    try:
        # Wait for message to appear with checkmark (sent indicator)
        # Look for the last message bubble with a checkmark
        WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.XPATH, '//span[@data-icon="msg-check" or @data-icon="msg-dblcheck"]'))
        )
        log("✓ Message delivery confirmed")
        return True
    except TimeoutException:
        log("⚠ Could not confirm message delivery")
        return False

def send_whatsapp_message_safe(number: str, text: str, attempt: int = 1) -> Dict[str, any]:
    """
    Send WhatsApp message with full validation and error handling
    Returns dict with status, message, and error_code
    """
    global driver

    max_attempts = 3

    try:
        if driver is None:
            driver = init_driver()
            log("Waiting for WhatsApp to load...")
            WebDriverWait(driver, 30).until(
                EC.presence_of_element_located((By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]'))
            )
            log("WhatsApp ready")

        log(f"📤 Sending to {number} (attempt {attempt}/{max_attempts})...")

        # Step 1: Reset to clean state
        reset_to_main_page()
        time.sleep(0.5)

        # Step 2: Find and clear search box
        try:
            search_box = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]'))
            )
            search_box.click()
            time.sleep(0.3)

            # Clear completely
            search_box.send_keys(Keys.CONTROL + "a")
            time.sleep(0.1)
            search_box.send_keys(Keys.BACKSPACE)
            time.sleep(0.3)

            # Type the phone number
            log(f"Searching for: {number}")
            search_box.send_keys(number)
            time.sleep(1.5)  # Wait for search results to load

            # Press Enter to open chat
            search_box.send_keys(Keys.ENTER)
            time.sleep(1)

        except TimeoutException:
            log("✗ Could not find search box")
            if attempt < max_attempts:
                return send_whatsapp_message_safe(number, text, attempt + 1)
            return {"status": "error", "message": "Search box not found", "error_code": "SEARCH_BOX_NOT_FOUND"}

        # Step 3: Validate number exists
        if not check_number_valid(number):
            # Clean up search box before returning error
            reset_to_main_page()
            return {"status": "error", "message": f"WhatsApp number {number} does not exist or is invalid", "error_code": "INVALID_NUMBER"}

        # Step 4: Wait for message box
        try:
            message_box = WebDriverWait(driver, 8).until(
                EC.presence_of_element_located((By.XPATH, '//div[@contenteditable="true"][@data-tab="10"]'))
            )
        except TimeoutException:
            log("✗ Message box not found")
            reset_to_main_page()  # Clean up before retry or error
            if attempt < max_attempts:
                return send_whatsapp_message_safe(number, text, attempt + 1)
            return {"status": "error", "message": "Could not open chat", "error_code": "CHAT_NOT_OPENED"}

        # Step 5: Type message carefully
        message_box.click()
        time.sleep(0.3)

        # Clear message box first (in case of residual text)
        message_box.send_keys(Keys.CONTROL + "a")
        message_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)

        # Type message
        log(f"Typing message: {text[:50]}...")
        message_box.send_keys(text)
        time.sleep(0.5)  # Wait for typing to complete

        # Step 6: Send message
        message_box.send_keys(Keys.ENTER)
        log("Message sent via Enter key")

        # Step 7: Verify delivery
        time.sleep(1)  # Give time for message to send
        if verify_message_sent():
            log(f"✓ Successfully sent to {number}")
            return {"status": "success", "message": f"Message sent to {number}"}
        else:
            log(f"⚠ Message sent but delivery not confirmed for {number}")
            return {"status": "success", "message": f"Message sent to {number} (delivery not confirmed)"}

    except Exception as e:
        log(f"✗ Error on attempt {attempt}: {str(e)}")

        # Take screenshot on error
        try:
            error_screenshot = f"/tmp/error_{number}_{int(time.time())}.png"
            driver.save_screenshot(error_screenshot)
            log(f"Error screenshot saved: {error_screenshot}")
        except:
            pass

        # Retry logic
        if attempt < max_attempts:
            log(f"Retrying... ({attempt}/{max_attempts})")
            time.sleep(2)  # Wait before retry
            return send_whatsapp_message_safe(number, text, attempt + 1)

        return {"status": "error", "message": f"Failed after {max_attempts} attempts: {str(e)}", "error_code": "SEND_FAILED"}

async def process_queue():
    """Process messages from queue one at a time"""
    global is_processing, message_queue, batches

    while True:
        try:
            # Get next message from queue
            task = await message_queue.get()

            if task is None:  # Shutdown signal
                break

            # Check if it's a batch message (5 elements) or single message (3 elements)
            if len(task) == 5:
                number, text, future, batch_id, idx = task
                is_batch = True
            else:
                number, text, future = task
                is_batch = False
                batch_id = None
                idx = None

            async with processing_lock:
                is_processing = True
                msg_preview = text[:30] if len(text) <= 30 else text[:27] + "..."
                log(f"Processing: {number} \"{msg_preview}\" (queue size: {message_queue.qsize()})")

                # Process in thread pool to avoid blocking
                loop = asyncio.get_event_loop()
                executor = ThreadPoolExecutor(max_workers=1)

                try:
                    result = await asyncio.wait_for(
                        loop.run_in_executor(executor, send_whatsapp_message_safe, number, text),
                        timeout=90  # 90 seconds total timeout
                    )

                    # Update batch tracking if this is a batch message
                    if is_batch and batch_id in batches:
                        batches[batch_id]["completed"] += 1
                        batches[batch_id]["results"].append({
                            "index": idx,
                            "number": number,
                            "status": "success",
                            "message": result.get("message", "Sent")
                        })

                        # Mark batch as completed if all messages processed
                        total_processed = batches[batch_id]["completed"] + batches[batch_id]["failed"]
                        if total_processed >= batches[batch_id]["total"]:
                            batches[batch_id]["status"] = "completed"
                            log(f"📦 Batch {batch_id}: Completed ({batches[batch_id]['completed']} sent, {batches[batch_id]['failed']} failed)")

                    future.set_result(result)

                except asyncio.TimeoutError:
                    error_result = {"status": "error", "message": "Request timed out after 90s", "error_code": "TIMEOUT"}

                    if is_batch and batch_id in batches:
                        batches[batch_id]["failed"] += 1
                        batches[batch_id]["results"].append({
                            "index": idx,
                            "number": number,
                            "status": "error",
                            "error": "Timeout"
                        })

                        total_processed = batches[batch_id]["completed"] + batches[batch_id]["failed"]
                        if total_processed >= batches[batch_id]["total"]:
                            batches[batch_id]["status"] = "completed"

                    future.set_result(error_result)

                except Exception as e:
                    error_result = {"status": "error", "message": str(e), "error_code": "UNKNOWN_ERROR"}

                    if is_batch and batch_id in batches:
                        batches[batch_id]["failed"] += 1
                        batches[batch_id]["results"].append({
                            "index": idx,
                            "number": number,
                            "status": "error",
                            "error": str(e)
                        })

                        total_processed = batches[batch_id]["completed"] + batches[batch_id]["failed"]
                        if total_processed >= batches[batch_id]["total"]:
                            batches[batch_id]["status"] = "completed"

                    future.set_result(error_result)

                finally:
                    executor.shutdown(wait=False)
                    is_processing = False

            message_queue.task_done()

            # Small delay between messages
            await asyncio.sleep(0.5)

        except Exception as e:
            log(f"Queue processing error: {e}")
            await asyncio.sleep(1)

@app.post("/send/", response_model=MessageResponse)
async def send_message(message: WhatsAppMessage) -> Dict[str, any]:
    """
    Send a WhatsApp message (queued for sequential processing)

    - **number**: Phone number with country code (e.g., 447520655050 without +)
    - **text**: Message text to send
    """
    # Create future for result
    future = asyncio.Future()

    # Add to queue
    await message_queue.put((message.number, message.text, future))
    queue_position = message_queue.qsize()

    # Log with message preview for tracking
    msg_preview = message.text[:30] if len(message.text) <= 30 else message.text[:27] + "..."
    log(f"📥 Queued message to {message.number} (position: {queue_position}): \"{msg_preview}\"")

    # Wait for result
    try:
        result = await asyncio.wait_for(future, timeout=120)  # 2 minute max wait

        if result["status"] == "error":
            raise HTTPException(
                status_code=400 if result.get("error_code") == "INVALID_NUMBER" else 500,
                detail=result["message"]
            )

        result["queue_position"] = queue_position
        return result

    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Request timed out in queue")

@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "status": "ok",
        "message": "WhatsApp Message Server is running",
        "queue_size": message_queue.qsize(),
        "is_processing": is_processing
    }

@app.get("/screenshot")
async def get_screenshot():
    """Get screenshot of current browser state (for QR code scanning)"""
    global driver
    if driver is None:
        init_driver()

    screenshot_path = "/tmp/whatsapp_screenshot.png"
    driver.save_screenshot(screenshot_path)

    from fastapi.responses import FileResponse
    return FileResponse(screenshot_path, media_type="image/png")

@app.get("/queue")
async def queue_status():
    """Get current queue status"""
    return {
        "queue_size": message_queue.qsize(),
        "is_processing": is_processing
    }

@app.post("/send-bulk/", response_model=BulkMessageResponse)
async def send_bulk_messages(request: BulkMessageRequest) -> Dict:
    """
    Send multiple WhatsApp messages in order (returns immediately)

    - **messages**: Array of {number, text} objects

    Returns a batch_id to track progress via /batch/{batch_id}
    """
    batch_id = str(uuid.uuid4())
    total = len(request.messages)

    # Initialize batch tracking
    batches[batch_id] = {
        "total": total,
        "completed": 0,
        "failed": 0,
        "results": [],
        "status": "processing"
    }

    log(f"📦 Batch {batch_id}: Queuing {total} messages")

    # Queue all messages with batch tracking
    for idx, msg in enumerate(request.messages):
        future = asyncio.Future()
        await message_queue.put((msg.number, msg.text, future, batch_id, idx))

    return {
        "batch_id": batch_id,
        "total_messages": total,
        "status": "queued",
        "message": f"Batch of {total} messages queued for processing"
    }

@app.get("/batch/{batch_id}")
async def get_batch_status(batch_id: str):
    """Get status of a bulk message batch"""
    if batch_id not in batches:
        raise HTTPException(status_code=404, detail="Batch ID not found")

    batch = batches[batch_id]
    return {
        "batch_id": batch_id,
        "total": batch["total"],
        "completed": batch["completed"],
        "failed": batch["failed"],
        "status": batch["status"],
        "progress": f"{batch['completed'] + batch['failed']}/{batch['total']}",
        "results": batch["results"]
    }

@app.on_event("startup")
async def startup_event():
    """Initialize driver and start queue processor"""
    init_driver()
    # Start queue processor
    asyncio.create_task(process_queue())
    log("Queue processor started")

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    global driver, message_queue

    # Stop queue processor
    await message_queue.put(None)

    if driver:
        driver.quit()

    log("Server shutdown complete")

if __name__ == "__main__":
    # Listen on all interfaces so it can be accessed from n8n
    uvicorn.run(app, host="0.0.0.0", port=8000)
