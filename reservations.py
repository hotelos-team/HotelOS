import json
from dataclasses import dataclass
from pydantic import BaseModel
from fastapi import APIRouter,HTTPException
from storage import read_data, write_data
import time
import threading
import simulation_clock

router = APIRouter()


def room_cleaning(room_id: int):
    time.sleep(30)

    room_types = read_data("rooms.json")
    for group in room_types:
        for room in group["room"]:

            if room["room_id"] == room_id:

                if room["clean"]:
                    raise HTTPException(
                        status_code=409,
                        detail="Room does not require cleaning"
                    )

                if room["status"] != "empty":
                    raise HTTPException(
                        status_code=409,
                        detail="Room is occupied"
                    )
                room["clean"] = True
                room["status"] = "empty"

                write_data("rooms.json", room_types)

                return {"message": "Housekeeping completed"}

    raise HTTPException(
        status_code=404,
        detail="Room ID not found"
    )


@router.get("/rooms/{room_type}",tags=["Room Searching"])
def get_available_rooms(room_type: str):
    room_types = read_data("rooms.json")

    for group in room_types:
        if group["type"] == room_type:
            available_rooms = []

            for room in group["room"]:
                if room["status"] == "empty" and room["clean"] is True:
                    available_rooms.append(room)

            return available_rooms

    raise HTTPException(
        status_code=404,
        detail="Invalid room type"
    )
