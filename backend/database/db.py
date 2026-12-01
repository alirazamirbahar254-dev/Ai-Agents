from dotenv import load_dotenv
import psycopg

load_dotenv()

import os

connection = psycopg.connect(

  user = os.getenv("DB_USER"),
  host = os.getenv("DB_HOST"),
  dbname = os.getenv("DB_NAME"),
  password = os.getenv("DB_PASSWORD"),
  port = os.getenv("DB_PORT"),

)

# cursor SQL queries execute karne ke liye use hota hai.
cursor = connection.cursor()
