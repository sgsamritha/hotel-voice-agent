import pandas as pd
import sqlite3

# Load the Kaggle CSV
df = pd.read_csv("hotel_bookings.csv")

# Keep only useful columns and clean up
df = df[[
    "hotel", "arrival_date_year", "arrival_date_month", "arrival_date_day_of_month",
    "stays_in_weekend_nights", "stays_in_week_nights", "adults", "children",
    "reserved_room_type", "adr", "is_canceled", "reservation_status"
]].copy()

df["children"] = df["children"].fillna(0)

# Connect to SQLite (creates hotel.db file)
conn = sqlite3.connect("hotel.db")
df.to_sql("bookings", conn, if_exists="replace", index=False)

# Create a simple rooms table derived from room types
room_types = df["reserved_room_type"].unique()
rooms_data = []
base_price = 1000
for i, rt in enumerate(sorted(room_types)):
    for n in range(1, 4):  # 3 rooms per type
        rooms_data.append({
            "room_number": f"{rt}{n}0{i}",
            "type": rt,
            "price": base_price + (i * 500),
            "available": 1
        })

rooms_df = pd.DataFrame(rooms_data)
rooms_df.to_sql("rooms", conn, if_exists="replace", index=False)

conn.commit()
conn.close()

print("Database created: hotel.db")
print(f"Rooms table: {len(rooms_df)} rooms")
print(f"Bookings table: {len(df)} historical records")