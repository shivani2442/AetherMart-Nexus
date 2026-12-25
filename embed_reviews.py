#!/usr/bin/env python3
"""
AetherMart Nexus Review Embedding Generator
Generates embeddings for all reviews and loads them into MariaDB.
"""

import pymysql
from google import genai
from google.genai import types
import time
import sys
import os

# =====================================================================
# CONFIGURATION FROM ENVIRONMENT
# =====================================================================
DB_USER = os.environ.get('DB_USER', 'root')
DB_PASS = os.environ['DB_PASSWORD']
DB_HOST = os.environ.get('DB_HOST', '127.0.0.1')
DB_NAME = os.environ.get('DB_NAME', 'aethermart_db')

# --- IMPORTANT ---
API_KEY = os.environ["GEMINI_API_KEY"]

MODEL_NAME = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIMENSION = 768  # Gemini embedding-001

# Database Configuration
DB_CONFIG = {
    'host': DB_HOST,
    'port': int(os.environ.get('DB_PORT', '3306')),
    'user': DB_USER,
    'password': DB_PASS,
    'database': DB_NAME,
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor
}
# =====================================================================

def connect_db():
    """Establish database connection"""
    try:
        connection = pymysql.connect(**DB_CONFIG)
        print("✅ Connected to MariaDB successfully!")
        return connection
    except Exception as e:
        print(f"❌ Error connecting to database: {e}")
        raise

def prepare_reviews_table(connection):
    """Adds vector column and index to Reviews table"""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS count FROM information_schema.PARTITIONS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='Reviews' AND PARTITION_NAME IS NOT NULL", (DB_NAME,))
            if cursor.fetchone()['count']:
                cursor.execute("ALTER TABLE Reviews REMOVE PARTITIONING")
            cursor.execute("DROP INDEX IF EXISTS idx_review_embedding ON Reviews")
            cursor.execute("ALTER TABLE Reviews ADD COLUMN IF NOT EXISTS review_embedding VECTOR(768) NULL")
            cursor.execute("ALTER TABLE Reviews MODIFY COLUMN review_embedding VECTOR(768) NULL")
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def fetch_reviews(connection):
    """Fetch all reviews with text"""
    try:
        with connection.cursor() as cursor:
            # We'll vectorize ALL reviews, even ones with just text,
            # but we'll focus on those with text.
            cursor.execute("""
                SELECT review_id, rating, review_text
                FROM Reviews
                WHERE review_text IS NOT NULL AND review_text != ''
                AND review_embedding IS NULL
            """)
            reviews = cursor.fetchall()
            print(f"✅ Fetched {len(reviews)} reviews to be vectorized.")
            return reviews
    except Exception as e:
        print(f"❌ Error fetching reviews: {e}")
        raise

def generate_embeddings_gemini(reviews):
    """Generate embeddings using Google Gemini API"""
    print(f"\n🔄 Initializing Google Gemini API...")
    
    client = genai.Client(api_key=API_KEY)
    
    print(f"🔄 Generating embeddings using {MODEL_NAME}...")
    embeddings_data = []
    failed_reviews = []
    
    for i, review in enumerate(reviews, 1):
        # --- FEATURE ENGINEERING ---
        # We combine rating and text for better semantic context.
        text_to_embed = (
            f"Review Text: {review['review_text']} "
            f"Rating: {review['rating']}/5"
        )
        
        try:
            # Generate embedding using Gemini
            result = client.models.embed_content(
                model=MODEL_NAME,
                contents=text_to_embed,
                config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT", output_dimensionality=768) # Store this vector
            )
            
            embedding = result.embeddings[0].values
            
            embeddings_data.append({
                'review_id': review['review_id'],
                'embedding': embedding
            })
            
            if i % 10 == 0 or i == len(reviews):
                print(f"   Progress: {i}/{len(reviews)} reviews embedded")
            
            # Rate limiting: 60 requests/minute
            time.sleep(1.1)
                
        except Exception as e:
            print(f"⚠️  Error embedding review {review['review_id']}: {e}")
            failed_reviews.append(review['review_id'])
            time.sleep(2)
    
    print(f"\n✅ Generated embeddings for {len(embeddings_data)} reviews")
    if failed_reviews:
        print(f"⚠️  Failed reviews: {failed_reviews}")
    
    return embeddings_data

def vector_to_string(vector):
    """Convert vector list to MariaDB VECTOR format string"""
    vector_str = '[' + ','.join([f"{v:.8f}" for v in vector]) + ']'
    return vector_str

def load_embeddings_to_db(connection, embeddings_data):
    """Load embeddings into MariaDB"""
    print("\n🔄 Loading embeddings into database...")
    
    try:
        with connection.cursor() as cursor:
            update_count = 0
            errors = []
            
            for data in embeddings_data:
                review_id = data['review_id']
                embedding_vector = vector_to_string(data['embedding'])
                
                try:
                    # Update review with embedding
                    sql = """
                        UPDATE Reviews 
                        SET review_embedding = VEC_FromText(%s)
                        WHERE review_id = %s
                    """
                    cursor.execute(sql, (embedding_vector, review_id))
                    update_count += 1
                    
                    if update_count % 10 == 0 or update_count == len(embeddings_data):
                        connection.commit()
                        print(f"   Progress: {update_count}/{len(embeddings_data)} reviews updated")
                        
                except Exception as e:
                    print(f"⚠️  Error updating review {review_id}: {e}")
                    errors.append(review_id)
            
            # Final commit
            connection.commit()
            print(f"\n✅ Successfully loaded embeddings for {update_count} reviews!")
            
    except Exception as e:
        connection.rollback()
        print(f"❌ Error loading embeddings: {e}")
        raise

def main():
    """Main execution function"""
    print("=" * 70)
    print("       AetherMart Nexus REVIEW Embedding Generator")
    print("=" * 70)
    
    connection = None
    
    try:
        connection = connect_db()
        prepare_reviews_table(connection)
        reviews = fetch_reviews(connection)
        
        if not reviews:
            print("⚠️  No reviews found to vectorize (or they are all done).")
            return
        
        response = input(f"\nFound {len(reviews)} reviews. Proceed? (y/n): ")
        if response.lower() != 'y':
            print("❌ Cancelled by user")
            return
        
        embeddings_data = generate_embeddings_gemini(reviews)
        
        if not embeddings_data:
            print("❌ No embeddings generated. Check API key and network.")
            return
        
        load_embeddings_to_db(connection, embeddings_data)
        
        print("\n" + "=" * 70)
        print("✅ REVIEW EMBEDDING GENERATION COMPLETE!")
        print("=" * 70)
        
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
    finally:
        if connection:
            connection.close()
            print("\n🔒 Database connection closed")

if __name__ == "__main__":
    main()
