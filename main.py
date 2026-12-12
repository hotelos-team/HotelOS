import json
import os
from json import JSONDecodeError

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from datetime import date
from prebook import router as prebook_router
from routers.pricing import router as pricing_router
from routers.stays import router as stays_router
from revenue import router as revenue_router
from services import router as service_router
from reservations import router as reservations_router


load_dotenv("important.env")
BASE_DIR=Path(__file__).resolve().parent
ROOMS_DIR=BASE_DIR / "rooms.json"
USERS_DIR=BASE_DIR / "users.json"

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(prebook_router)
app.include_router(pricing_router)
app.include_router(stays_router)
app.include_router(revenue_router)
app.include_router(service_router)
app.include_router(reservations_router)

class User(BaseModel):
    username: str=Field(min_length=1,max_length=20)
    password: str=Field(min_length=1,max_length=20)

class ROLE(BaseModel):
    x_role:str = Field(min_length=1,max_length=10)
    password: str = Field(min_length=1)

@app.get("/", tags=["Server"])
def home():
    return {"OUR FIRST PROJECT ": "HOTEL OS"}


@app.get("/health", tags=["Server"])
def health():
    return {"status": "ok"}

#bill=room bill+services bill
@app.get("/bill/{reservation_id}",tags=["Billing"])
def bill(reservation_id:str=""):
    if room_bill(reservation_id)==None or reservation_id=="":
        raise HTTPException(status_code=400, detail="reservation_id is invalid")
    elif services_bill(reservation_id)==None:
        final_bill=room_bill(reservation_id)
    else:
        final_bill=room_bill(reservation_id)+services_bill(reservation_id)//100
    return {"amount to be paid":final_bill}

@app.post("/payments/{reservation_id}",tags=["Billing"])
def payments(role:ROLE , reservation_id:str=""):
    check_role(role.x_role, allowed=["admin"])
    if(reservation_id==""):
        raise HTTPException(status_code=422, detail="bad request")
    if(admin_or_service_login(role)!="success"):
        raise HTTPException(status_code=401,detail="unauthorized")

    try:
        with open("reservations.json", "r") as file:
            data=json.load(file)
    except JSONDecodeError:
        raise HTTPException(status_code=400, detail="reservations.json file is empty")

    updated_reservation=None
    for r in data:
        if(r.get("reservation_id") == reservation_id):
            r["payment"]="done"
            updated_reservation=r
            break

    if updated_reservation==None:
        raise HTTPException(status_code=404, detail="reservation_id not found")

    with open("reservations.json", "w") as file:
        json.dump(data, file, indent=2)

    return {"status":"paid","reservation_id":reservation_id}







# Gives the users.json file asked by Admin only
@app.post("/users", tags=["Server"])
def users_data(role:ROLE):
    if check_role(role.x_role, allowed=["admin"])== None and admin_or_service_login(role) == "success":
        data=data_giver_user()
        return data
    else:
        raise HTTPException(status_code=403, detail=f"The role {role.x_role} is not allowed to see")


# Gives rooms.json only if the x_role is Admin
@app.post("/rooms", tags=["Server"])
def rooms_data(role:ROLE):
    if check_role(role.x_role, allowed=["admin"]) is None and admin_or_service_login(role) == "success":
        room=data_giver_room()
        return room
    else:
        raise HTTPException(status_code=403, detail=f"The role {role.x_role} is not allowed to see")


# Checks roles: Admin | Service | User (returns None if valid)
def check_role(x_role, allowed):
    if x_role not in allowed:
        raise HTTPException(status_code=403, detail=f"The role \'{x_role}\' is not allowed in {allowed}")
    if x_role not in ("user", "admin", "service"):
        raise HTTPException(status_code=401, detail="Send the header X-Role with admin or service or user")


@app.post("/signup/", tags=["USER"],status_code=201)
def sign_up(users:User, x_role: str = "user"):
    check_role(x_role, allowed=["user"])
    if(users.username.lower()=="admin" or users.username.lower()=="service"):
        raise HTTPException(status_code=400, detail=f"The role {users.username} not allowed")
    if not os.path.exists("users.json"):
        with open("users.json", "w") as file:
            json.dump([], file, indent=2)

    data = data_giver_user() or []

    if users.username.strip() == "" or users.password.strip() == "":
        raise HTTPException(status_code=400, detail="invalid entry")

    for user in data:
        if users.username == user.get("username"):
            raise HTTPException(status_code=409, detail=f"Conflict {users.username} already exists")

    new_id = find_largest_id() + 1
    new_entry = {
        "user_id": new_id,
        "username": users.username.strip(),
        "password": encrypter(users.password.strip()),
    }
    data.append(new_entry)

    with open("users.json", "w") as file:
        json.dump(data, file, indent=2)

    return "success"

#post just to accept the request body of User
@app.post("/login", tags=["USER"])
def login(users:User , x_role: str = "user"):
    check_role(x_role, allowed=["user"])

    if not os.path.exists("users.json"):
        raise HTTPException(status_code=404, detail="users.json file does not exist")

    try:
        data=data_giver_user()
    except JSONDecodeError:
        raise HTTPException(status_code=400, detail="users json file is empty")

    for user in data:
        if user.get("username") == users.username:
            if decrypter(user.get("password")) == users.password:
                return "login successful"
            raise HTTPException(status_code=401,detail="unauthorized")

    raise HTTPException(status_code=404, detail="user not found in the file")


@app.post("/staff_login", tags=["Staff"])
def admin_or_service_login(role:ROLE):
    check_role(role.x_role, allowed=["admin", "service"])
    if role.x_role == "admin" and role.password == os.getenv("Admin_pass"):
        return "success"
    elif role.x_role == "service" and role.password == os.getenv("Service_pass"):
        return "success"
    raise HTTPException(status_code=403, detail="The x_role or password is incorrect")


@app.get("/customers/id/{username}", tags=["Searching"])
def customer_id(username: str):
    if not os.path.exists("users.json"):
        raise HTTPException(status_code=404, detail="user data null")

    all_data = data_giver_user() or []
    user = None
    for u in all_data:
        if u.get("username", "").strip() == username.strip():
            user = u
            break
    if not user:
        raise HTTPException(status_code=404, detail="user doesn't exist")

    user_id = user.get("user_id") or user.get("id")

    reservations = []
    if os.path.exists("reservations.json"):
        with open("reservations.json", "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if type(loaded) is list:
                reservations = loaded

    user_res = [r for r in reservations if str(r.get("user_id")) == str(user_id)]

    return {
        "user_id": user_id,
        "rooms_booked": len(user_res),
        "total_bill": sum(r.get("total_price", 0) for r in user_res),
        "days_stayed": sum(r.get("price_breakdown", {}).get("nights", 0) for r in user_res),
    }


@app.get("/customers/search/{id}", tags=["Searching"])
def customer_search(id: int):
    users = data_giver_user() or []
    user = None
    for u in users:
        if (u.get("user_id") or u.get("id")) == id:
            user = u
            break
    if not user:
        raise HTTPException(status_code=404, detail="id doesn't exist")

    reservations = []
    if os.path.exists("reservations.json"):
        with open("reservations.json", "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if type(loaded) is list:
                reservations = loaded

    user_res = [r for r in reservations if str(r.get("user_id")) == str(id)]

    return {
        "username": user.get("username"),
        "rooms_booked": len(user_res),
        "total_bill": sum(r.get("total_price", 0) for r in user_res),
        "days_stayed": sum(r.get("price_breakdown", {}).get("nights", 0) for r in user_res),
    }


@app.delete("/customer/delete/", tags=["Delete"],status_code=204)
def delete_customer(users:User, x_role: str = "user"):
    check_role(x_role, allowed=["user", "admin"])

    if not os.path.exists("users.json"):
        raise HTTPException(status_code=404, detail="file doesn't exist")

    all_data = data_giver_user() or []
    clean_username = users.username.strip()

    for user in all_data:
        if user.get("username") == clean_username:
            if decrypter(user.get("password")) != users.password:
                raise HTTPException(status_code=403, detail="password incorrect")

            all_data.remove(user)
            with open("users.json", "w") as file:
                json.dump(all_data, file, indent=2)

            return {"message": "deleted"}

    raise HTTPException(status_code=404, detail="User doesn't exist")




#HELPER FUNCTIONS
# Gives the largest user_id number from users.json safely
def find_largest_id():
    data = data_giver_user() or []
    max_id = 0
    for user in data:
        uid = user.get("user_id") or user.get("id") or 0
        if uid > max_id:
            max_id = uid
    return max_id


def data_giver_user():
    if USERS_DIR.exists():
        try:
            with open(USERS_DIR, "r", encoding="utf-8") as f:
                users = json.load(f)
                return users
        except JSONDecodeError:
            raise HTTPException(status_code=400, detail="users.json file is empty")
    else:
        raise HTTPException(status_code=404, detail="file doesn't exist")


def data_giver_room():
    if ROOMS_DIR.exists():
        try:
            with open(ROOMS_DIR, "r", encoding="utf-8") as f:
                room= json.load(f)
                return room
        except JSONDecodeError:
            raise HTTPException(status_code=400, detail="rooms.json file is empty")
    else:
        raise HTTPException(status_code=404, detail="file doesn't exist")


def encrypter(text: str) -> str:
    a = int(os.getenv("a"))
    b = int(os.getenv("b"))
    if text is None:
        raise HTTPException(status_code=404, detail="null data in encrypter")
    return "".join(chr(ord(ch) * a + b) for ch in text)


def decrypter(text: str) -> str:
    a = int(os.getenv("a"))
    b = int(os.getenv("b"))
    if text is None:
        raise HTTPException(status_code=404, detail="null data in encrypter")
    return "".join(chr((ord(ch) - b) //  a) for ch in text)



def room_bill(reservation_id:str=""):
    if reservation_id=="":
        raise HTTPException(status_code=422, detail="bad request")

    if os.path.exists("reservations.json"):
        try:
            with open("reservations.json", "r") as file:
                data = json.load(file)
                for u in data:
                    if u.get("reservation_id") == reservation_id:
                        return u.get("total_price")
        except JSONDecodeError:
            raise HTTPException(status_code=400, detail="reservations.json file is empty")
    else:
        raise HTTPException(status_code=404, detail="reservations.json file not found")

def services_bill(reservation_id:str=""):
    if reservation_id=="":
        raise HTTPException(status_code=422, detail="bad request")

    if os.path.exists("services.json"):
        try:
            with open("services.json", "r") as file:
                data=json.load(file)
                amt=0.0
                for s in data:
                    if s.get("reservation_id") == reservation_id:
                        amt+=s.get("amount_paise")

                return amt
        except JSONDecodeError:
            raise HTTPException(status_code=400, detail="services.json file is empty")

    else:
        raise HTTPException(status_code=404, detail="services.json file not found")
