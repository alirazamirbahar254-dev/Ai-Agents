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

# file read kerne kelie 
with open("database/schema.sql", "r") as file:
  schema =  file.read()

# cursor.execute(schema) — SQL commands execute karega.
# cursor.execute(schema)

# connection.commit() — changes database mein permanently save karega.
connection.commit()
print("Tables created successfully!")

# cursor.execute("insert into memory (memory) values ('hello world')")
connection.commit()