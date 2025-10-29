#!/usr/bin/env python3
"""
Scrape Google Maps Reviews and Extract Owner Names using OpenRouter Free Model
Requirements: pip install requests beautifulsoup4 selenium openpyxl pandas
"""

import pandas as pd
import requests
import json
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
import re


# ============================================================================
# CONFIGURATION
# ============================================================================

OPENROUTER_API_KEY = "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"  # Get free key at: https://openrouter.ai/keys
OPENROUTER_MODEL = "z-ai/glm-4.5-air:free"  # Free model
INPUT_FILE = "dataset_crawler-google-places_2025-10-25_09-55-30-577.xlsx"
OUTPUT_FILE = "plumbers_with_extracted_names-2025-10-25_09-55-30-577.xlsx"


# ============================================================================
# STEP 1: SCRAPE GOOGLE MAPS REVIEWS
# ============================================================================

def setup_selenium_driver():
    """Setup headless Chrome driver"""
    chrome_options = Options()
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36")
    
    driver = webdriver.Chrome(options=chrome_options)
    return driver


def scrape_google_maps_reviews(url, max_reviews=20):
    """
    Scrape reviews from a Google Maps business page
    Returns list of review texts
    """
    print(f"  🔍 Scraping: {url[:60]}...")
    
    driver = None
    try:
        driver = setup_selenium_driver()
        driver.get(url)
        
        # Wait for reviews to load
        time.sleep(3)
        
        # Try to find and click "More reviews" or scroll
        try:
            # Click on reviews tab if exists
            reviews_button = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.XPATH, "//button[contains(@aria-label, 'Reviews')]"))
            )
            reviews_button.click()
            time.sleep(2)
        except:
            pass
        
        # Scroll to load more reviews
        for _ in range(3):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(1)
        
        # Extract review texts
        reviews = []
        
        # Try multiple selectors for reviews
        review_selectors = [
            "div.MyEned",  # Common Google Maps review class
            "div.wiI7pd",
            "span.wiI7pd",
            "div[data-review-id]",
            "div.jftiEf"
        ]
        
        for selector in review_selectors:
            try:
                review_elements = driver.find_elements(By.CSS_SELECTOR, selector)
                if review_elements:
                    for element in review_elements[:max_reviews]:
                        text = element.text.strip()
                        if text and len(text) > 10:
                            reviews.append(text)
                    if reviews:
                        break
            except:
                continue
        
        # Fallback: Get all text and try to extract reviews
        if not reviews:
            page_text = driver.find_element(By.TAG_NAME, "body").text
            # Look for review-like patterns (sentences with punctuation)
            sentences = re.split(r'[.!?]\s+', page_text)
            reviews = [s.strip() for s in sentences if len(s.strip()) > 20 and len(s.strip()) < 500][:max_reviews]
        
        driver.quit()
        
        if reviews:
            print(f"  ✅ Found {len(reviews)} reviews")
            return reviews
        else:
            print(f"  ⚠️  No reviews found")
            return []
    
    except Exception as e:
        print(f"  ❌ Error scraping: {str(e)}")
        if driver:
            driver.quit()
        return []


# ============================================================================
# STEP 2: USE OPENROUTER FREE MODEL TO EXTRACT NAMES
# ============================================================================

def extract_owner_names_with_llm(reviews_list, business_name):
    """
    Use OpenRouter free model to extract owner/worker names from reviews
    """
    if not reviews_list:
        return "No reviews available"
    
    # Combine reviews
    reviews_text = "\n\n".join([f"Review {i+1}: {review}" for i, review in enumerate(reviews_list[:10])])
    
    # Create prompt for LLM
    prompt = f"""You are analyzing customer reviews for a plumbing business called "{business_name}".

Your task: Extract the names of plumbers, technicians, or owners mentioned in these reviews.

Rules:
1. Only extract FIRST NAMES or FULL NAMES of actual people (not company names)
2. Look for patterns like "John was great", "Thanks to Mike", "Dave fixed it", etc.
3. Common plumber names: John, Mike, Dave, Steve, James, Tom, Chris, etc.
4. If NO names are found, respond with: "IMPOSSIBLE - no names mentioned"
5. List each unique name only once

Reviews:
{reviews_text}

Response format:
Names found: [list names separated by commas]
OR
IMPOSSIBLE - no names mentioned

Your response:"""

    try:
        response = requests.post(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": OPENROUTER_MODEL,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "max_tokens": 200,
                "temperature": 0.3
            },
            timeout=30
        )
        
        if response.status_code == 200:
            result = response.json()
            extracted_text = result['choices'][0]['message']['content'].strip()
            
            # Clean up the response
            if "IMPOSSIBLE" in extracted_text.upper():
                return "IMPOSSIBLE - no names mentioned in reviews"
            
            # Extract names from response
            if "Names found:" in extracted_text:
                names = extracted_text.split("Names found:")[1].strip()
                return names if names else "IMPOSSIBLE - no names mentioned"
            
            return extracted_text
        
        else:
            return f"API Error: {response.status_code}"
    
    except Exception as e:
        return f"Error: {str(e)}"


# ============================================================================
# STEP 3: MAIN PROCESSING FUNCTION
# ============================================================================

def process_plumbers_file(input_file, output_file):
    """
    Main function to process the Excel file
    """
    print("=" * 70)
    print("GOOGLE MAPS REVIEW SCRAPER + NAME EXTRACTOR")
    print("Using OpenRouter Free Model (Qwen)")
    print("=" * 70)
    
    # Check API key
    if OPENROUTER_API_KEY == "YOUR_API_KEY_HERE":
        print("\n❌ ERROR: Please set your OpenRouter API key!")
        print("Get free key at: https://openrouter.ai/keys")
        print("Then update OPENROUTER_API_KEY in the script")
        return
    
    # Read input file
    print(f"\n📖 Reading {input_file}...")
    df = pd.read_excel(input_file)
    df = df.iloc[:3]
    print(f"✅ Loaded {len(df)} businesses")
    
    # Add new columns
    df['scraped_reviews'] = None
    df['extracted_names'] = None
    df['processing_status'] = None
    
    # Process each business
    print(f"\n🚀 Starting to process {len(df)} businesses...\n")
    
    for idx, row in df.iterrows():
        business_name = row['title']
        url = row['url']
        
        print(f"\n[{idx+1}/{len(df)}] Processing: {business_name}")
        
        # Step 1: Scrape reviews
        reviews = scrape_google_maps_reviews(url, max_reviews=15)
        
        if not reviews:
            df.at[idx, 'scraped_reviews'] = "No reviews found"
            df.at[idx, 'extracted_names'] = "IMPOSSIBLE - no reviews available"
            df.at[idx, 'processing_status'] = "Failed - no reviews"
            continue
        
        # Store reviews
        df.at[idx, 'scraped_reviews'] = " ||| ".join(reviews[:5])  # Store first 5 for reference
        
        # Step 2: Extract names using LLM
        print(f"  🤖 Analyzing reviews with AI...")
        extracted_names = extract_owner_names_with_llm(reviews, business_name)
        
        df.at[idx, 'extracted_names'] = extracted_names
        df.at[idx, 'processing_status'] = "Success"
        
        print(f"  📝 Result: {extracted_names}")
        
        # Rate limiting - don't spam the API
        time.sleep(2)
        
        # Save progress every 5 businesses
        if (idx + 1) % 5 == 0:
            df.to_excel(output_file, index=False)
            print(f"\n💾 Progress saved ({idx+1}/{len(df)} completed)")
    
    # Final save
    print(f"\n\n💾 Saving final results to {output_file}...")
    
    # Create summary sheet
    summary_df = df[['title', 'phone', 'website', 'extracted_names', 'processing_status']]
    summary_df.to_excel(output_file, index=False)
    
    print("✅ DONE!")
    print(f"\n📊 Summary:")
    print(f"   Total businesses: {len(df)}")
    print(f"   Successfully processed: {(df['processing_status'] == 'Success').sum()}")
    print(f"   Names extracted: {(~df['extracted_names'].str.contains('IMPOSSIBLE', na=True)).sum()}")
    print(f"\n📁 Output saved to: {output_file}")


# ============================================================================
# ALTERNATIVE: SIMPLER VERSION WITHOUT SELENIUM (Manual Review Input)
# ============================================================================

def process_with_manual_reviews(input_file, output_file):
    """
    If you already have reviews in your Excel file, use this function
    Assumes you have a 'reviews' column with review text
    """
    print("📖 Reading file with existing reviews...")
    df = pd.read_excel(input_file)
    
    if 'reviews' not in df.columns:
        print("❌ No 'reviews' column found. Use the main function instead.")
        return
    
    df['extracted_names'] = None
    
    for idx, row in df.iterrows():
        reviews_text = row['reviews']
        business_name = row['title']
        
        if pd.isna(reviews_text):
            df.at[idx, 'extracted_names'] = "IMPOSSIBLE - no reviews"
            continue
        
        # Split reviews if they're combined
        reviews_list = reviews_text.split('|||') if '|||' in reviews_text else [reviews_text]
        
        print(f"[{idx+1}/{len(df)}] Analyzing {business_name}...")
        extracted = extract_owner_names_with_llm(reviews_list, business_name)
        df.at[idx, 'extracted_names'] = extracted
        
        time.sleep(2)  # Rate limiting
    
    df.to_excel(output_file, index=False)
    print(f"✅ Done! Saved to {output_file}")


# ============================================================================
# RUN THE SCRIPT
# ============================================================================

if __name__ == "__main__":
    print("\nSELECT MODE:")
    print("1. Scrape Google Maps reviews + extract names (FULL AUTOMATION)")
    print("2. Use existing reviews in Excel file (if you already have reviews)")
    print()
    
    mode = input("Enter mode (1 or 2): ").strip()
    
    process_plumbers_file(INPUT_FILE, OUTPUT_FILE)