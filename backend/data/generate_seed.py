"""Generate 50 synthetic GLA University student profiles, schedules, and parcels.
Ensures 100% fictional data with zero real PII.
Outputs both backend/data/mock_students.json and supabase/migrations/20261124000003_seed_synthetic_data.sql.
"""

import json
import os
import uuid

# Deterministic UUID generation for repeatable seeds
NAMESPACE = uuid.UUID('6ba7b810-9dad-11d1-80b4-00c04fd430c8')

FIRST_NAMES = [
    "Aarav", "Diya", "Kabir", "Ananya", "Rohan", "Isha", "Vihaan", "Aditi",
    "Vivaan", "Saanvi", "Aditya", "Meera", "Arjun", "Pooja", "Reyansh", "Sneha",
    "Mohammed", "Priya", "Sai", "Tanvi", "Pranav", "Riya", "Karan", "Kavya",
    "Dhruv", "Neha", "Varun", "Shruti", "Manish", "Divya", "Aryan", "Nisha",
    "Harsh", "Simran", "Yash", "Anushka", "Nikhil", "Shreya", "Kunal", "Mehak",
    "Dev", "Roshni", "Aakash", "Tanya", "Gaurav", "Payal", "Sameer", "Swati",
    "Alok", "Nikita"
]

LAST_NAMES = [
    "Sharma", "Verma", "Patel", "Singh", "Gupta", "Mehta", "Chopra", "Reddy",
    "Kumar", "Joshi", "Bhatia", "Nair", "Saxena", "Malhotra", "Agarwal", "Bansal",
    "Khan", "Mishra", "Pandey", "Yadav", "Trivedi", "Deshmukh", "Kulkarni", "Iyer"
]

COURSES = [
    ("Computer Science & Engineering", "B.Tech CSE"),
    ("Electronics & Communication", "B.Tech ECE"),
    ("Mechanical Engineering", "B.Tech ME"),
    ("Computer Applications", "BCA"),
    ("Master of Computer Applications", "MCA"),
]

HOSTEL_BLOCKS = [
    {
        "id": "11111111-1111-4111-8111-111111111101",
        "block_name": "Hostel Block A (Boys)",
        "campus_zone": "North Campus",
        "delivery_point_name": "Block A Reception Desk",
    },
    {
        "id": "11111111-1111-4111-8111-111111111102",
        "block_name": "Hostel Block B (Boys)",
        "campus_zone": "North Campus",
        "delivery_point_name": "Block B Common Room",
    },
    {
        "id": "11111111-1111-4111-8111-111111111103",
        "block_name": "Hostel Block C (Girls)",
        "campus_zone": "South Campus",
        "delivery_point_name": "Block C Security Desk",
    },
    {
        "id": "11111111-1111-4111-8111-111111111104",
        "block_name": "Wing D (PG & Research)",
        "campus_zone": "East Campus",
        "delivery_point_name": "Wing D Main Lobby",
    },
]

SUBJECTS = [
    "Operating Systems", "Data Structures & Algorithms", "Computer Networks",
    "Database Management Systems", "Artificial Intelligence", "Object Oriented Programming",
    "Software Engineering", "Cloud Computing", "Digital Signal Processing", "Discrete Mathematics"
]

def generate_synthetic_dataset():
    students = []
    schedules = []
    parcels = []

    # 1. Generate 50 Students
    for i in range(50):
        idx = i + 1
        roll_num = f"211500{100 + idx}"
        first_name = FIRST_NAMES[i % len(FIRST_NAMES)]
        last_name = LAST_NAMES[(i * 3) % len(LAST_NAMES)]
        full_name = f"{first_name} {last_name}"
        email = f"student{100 + idx}@example.com"
        phone = f"TEST-PHONE-{100 + idx}"
        dept, course = COURSES[i % len(COURSES)]
        year = (i % 4) + 1
        hostel = HOSTEL_BLOCKS[i % len(HOSTEL_BLOCKS)]
        room_prefix = hostel["block_name"].split()[1] # e.g. 'Block' or 'A'
        room_num = f"{room_prefix[0]}-{200 + (i % 30)}"
        student_id = str(uuid.uuid5(NAMESPACE, f"student-{roll_num}"))

        student_data = {
            "id": student_id,
            "roll_number": roll_num,
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "department": dept,
            "course": course,
            "year": year,
            "hostel_id": hostel["id"],
            "hostel_name": hostel["block_name"],
            "room_number": room_num,
        }
        students.append(student_data)

        # 2. Generate 3 Weekly Class Schedules per student
        days = [1, 2, 3, 4, 5] # Mon-Fri
        time_slots = [
            ("09:00:00", "11:00:00", "Lab-204"),
            ("11:30:00", "13:00:00", "LT-102"),
            ("14:00:00", "16:00:00", "Auditorium-3"),
        ]
        for slot_idx, slot in enumerate(time_slots):
            sched_id = str(uuid.uuid5(NAMESPACE, f"sched-{roll_num}-{slot_idx}"))
            day = days[(i + slot_idx) % len(days)]
            subj = SUBJECTS[(i + slot_idx) % len(SUBJECTS)]
            schedules.append({
                "id": sched_id,
                "student_id": student_id,
                "day_of_week": day,
                "subject_name": subj,
                "start_time": slot[0],
                "end_time": slot[1],
                "room_or_lab": slot[2],
                "is_active": True
            })

    # 3. Generate 12 Sample Parcels
    couriers = ["Amazon", "Flipkart", "Bluedart", "Delhivery"]
    statuses = ["ready_for_pickup", "received", "scanned", "collected"]
    for p_idx in range(12):
        target_student = students[p_idx % len(students)]
        courier = couriers[p_idx % len(couriers)]
        status = statuses[p_idx % len(statuses)]
        tracking = f"{courier[:3].upper()}{100000 + p_idx * 17}"
        shelf = f"Rack-{(p_idx % 5) + 1}-{p_idx + 1:02d}"
        parcel_id = str(uuid.uuid5(NAMESPACE, f"parcel-{tracking}"))

        parcels.append({
            "id": parcel_id,
            "tracking_number": tracking,
            "courier_partner": courier,
            "recipient_id": target_student["id"],
            "recipient_name_raw": target_student["full_name"],
            "recipient_phone_raw": target_student["phone"],
            "shelf_location": shelf,
            "status": status,
            "ocr_confidence": 0.94,
            "hostel_block_id": target_student["hostel_id"]
        })

    return {
        "hostels": HOSTEL_BLOCKS,
        "students": students,
        "schedules": schedules,
        "parcels": parcels
    }

def main():
    data = generate_synthetic_dataset()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    json_path = os.path.join(base_dir, "mock_students.json")

    # 1. Write mock_students.json
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"✓ Generated {len(data['students'])} mock students in {json_path}")

    # 2. Generate SQL migration script
    sql_lines = [
        "-- ==============================================================================",
        "-- UniDrop Migration: 20261124000003_seed_synthetic_data.sql",
        "-- Description: Safe, repeatable synthetic seed data for GLA University demo",
        "-- ZERO Real PII - Fictional student names, phone numbers, and schedules",
        "-- ==============================================================================",
        "",
        "-- 1. Seed Hostel Blocks",
    ]

    for h in data["hostels"]:
        sql_lines.append(
            f"INSERT INTO public.hostel_blocks (id, block_name, campus_zone, delivery_point_name, is_active) "
            f"VALUES ('{h['id']}', '{h['block_name']}', '{h['campus_zone']}', '{h['delivery_point_name']}', true) "
            f"ON CONFLICT (id) DO UPDATE SET block_name = EXCLUDED.block_name;"
        )

    sql_lines.append("\n-- 2. Seed Synthetic Students (50 Fictional Profiles)")
    for s in data["students"]:
        sql_lines.append(
            f"INSERT INTO public.students (id, roll_number, full_name, email, phone, department, course, year, hostel_id, room_number) "
            f"VALUES ('{s['id']}', '{s['roll_number']}', '{s['full_name']}', '{s['email']}', '{s['phone']}', '{s['department']}', '{s['course']}', {s['year']}, '{s['hostel_id']}', '{s['room_number']}') "
            f"ON CONFLICT (id) DO NOTHING;"
        )

    sql_lines.append("\n-- 3. Seed Class Schedules (Weekly Lecture Slots)")
    for sc in data["schedules"]:
        sql_lines.append(
            f"INSERT INTO public.class_schedules (id, student_id, day_of_week, subject_name, start_time, end_time, room_or_lab, is_active) "
            f"VALUES ('{sc['id']}', '{sc['student_id']}', {sc['day_of_week']}, '{sc['subject_name']}', '{sc['start_time']}', '{sc['end_time']}', '{sc['room_or_lab']}', true) "
            f"ON CONFLICT (id) DO NOTHING;"
        )

    sql_lines.append("\n-- 4. Seed Sample Parcels")
    for p in data["parcels"]:
        sql_lines.append(
            f"INSERT INTO public.parcels (id, tracking_number, courier_partner, recipient_id, recipient_name_raw, recipient_phone_raw, shelf_location, status, ocr_confidence, hostel_block_id) "
            f"VALUES ('{p['id']}', '{p['tracking_number']}', '{p['courier_partner']}', '{p['recipient_id']}', '{p['recipient_name_raw']}', '{p['recipient_phone_raw']}', '{p['shelf_location']}', '{p['status']}', {p['ocr_confidence']}, '{p['hostel_block_id']}') "
            f"ON CONFLICT (id) DO NOTHING;"
        )

    root_dir = os.path.dirname(os.path.dirname(base_dir))
    sql_path = os.path.join(root_dir, "supabase", "migrations", "20261124000003_seed_synthetic_data.sql")
    with open(sql_path, "w", encoding="utf-8") as f:
        f.write("\n".join(sql_lines) + "\n")
    print(f"✓ Generated SQL migration in {sql_path}")

if __name__ == "__main__":
    main()
