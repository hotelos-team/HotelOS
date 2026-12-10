"""Read-only report supporting HotelOS legacy rupee fields and integer paise.

advance_paid is a recorded advance, NOT proof of the full amount received.
Missing cumulative payments remain unknown. Never infer cash from stay status.
Canonical *_paise fields take precedence; invalid canonical fields are errors.
"""
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException
from services import authenticate, read_records, same_id, store_lock
from money_utils import add_rupee_fields

router = APIRouter(prefix='/api/revenue', tags=['Revenue'])


def admin_only(actor=Depends(authenticate)):
    if actor['role'] != 'Admin':
        raise HTTPException(403, 'Only Admin can view hotel revenue')
    return actor


def money(record, field):
    value = record.get(field)
    if type(value) is not int or value < 0:
        raise ValueError(f'{field} must be a nonnegative integer in paise')
    return value


def rupees_to_paise(value, field):
    if isinstance(value, bool) or value is None:
        raise ValueError(f'{field} must be a nonnegative rupee amount')
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > Decimal('1000000000000'):
            raise ValueError
        paise = amount * 100
        if paise != paise.to_integral_value():
            raise ValueError
        return int(paise)
    except (InvalidOperation, ValueError):
        raise ValueError(f'{field} must be a finite nonnegative rupee amount with at most 2 decimals')


def calculate_revenue(reservations, services):
    ids = [str(r.get('reservation_id', r.get('id'))) for r in reservations]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate reservation IDs; fix data before reporting')
    details, excluded = [], []
    room_charges = service_charges = room_known = service_known = 0
    outstanding = credit = 0
    for reservation in reservations:
        rid = reservation.get('reservation_id', reservation.get('id'))
        try:
            if rid is None:
                raise ValueError('Missing reservation ID')
            total = (money(reservation, 'room_total_paise')
                     if 'room_total_paise' in reservation else
                     rupees_to_paise(reservation.get('total_price'), 'total_price'))
            room_complete = 'room_paid_paise' in reservation
            service_complete = 'service_paid_paise' in reservation
            if room_complete:
                paid_room = money(reservation, 'room_paid_paise')
                room_source = 'room_paid_paise (cumulative)'
            elif 'advance_paid' in reservation:
                paid_room = rupees_to_paise(reservation['advance_paid'], 'advance_paid')
                room_source = 'advance_paid (advance only; final payments unknown)'
            else:
                paid_room = None
                room_source = 'unknown'
            paid_services = money(reservation, 'service_paid_paise') if service_complete else None
            completed = pending = 0
            for item in services:
                if not same_id(item.get('reservation_id'), rid):
                    continue
                amount = money(item, 'amount_paise')
                status = item.get('status')
                if status == 'completed':
                    completed += amount
                elif status in ('pending', 'in_progress'):
                    pending += amount
                elif status != 'cancelled':
                    raise ValueError(f'Unknown status for service {item.get("service_id")}')
            warnings = []
            if not room_complete:
                warnings.append('room_paid_paise missing: advance is shown separately from a verified cumulative total')
            if not service_complete:
                warnings.append('service_paid_paise missing: service payments are unknown, not zero')
            complete = room_complete and service_complete
            balance = total + completed - paid_room - paid_services if complete else None
            deposit = (total * 30 + 50) // 100
            details.append({
                'reservation_id': str(rid), 'room_total_paise': total,
                'checkin_30_percent_paise': deposit,
                'checkout_70_percent_paise': total - deposit,
                'room_collected_paise': paid_room if room_complete else None,
                'recorded_advance_paise': paid_room if not room_complete else None,
                'room_payment_source': room_source,
                'service_collected_paise': paid_services,
                'completed_service_charges_paise': completed,
                'pending_service_estimate_paise': pending,
                'remaining_balance_paise': max(0, balance) if complete else None,
                'credit_paise': max(0, -balance) if complete else None,
                'payments_complete': complete, 'warnings': warnings,
            })
            room_charges += total
            service_charges += completed
            room_known += paid_room if paid_room is not None else 0
            service_known += paid_services if paid_services is not None else 0
            if complete:
                outstanding += max(0, balance)
                credit += max(0, -balance)
        except ValueError as exc:
            excluded.append({'reservation_id': rid, 'problems': [str(exc)]})
    orphan_ids = [s.get('service_id') for s in services
                  if s.get('reservation_id') is None or str(s['reservation_id']) not in ids]
    complete = not excluded and not orphan_ids and all(r['payments_complete'] for r in details)
    room_complete = not excluded and not orphan_ids and all(r['room_collected_paise'] is not None for r in details)
    service_complete = not excluded and not orphan_ids and all(r['service_collected_paise'] is not None for r in details)
    return {
        'currency': 'INR', 'report_complete': complete,
        'room_collected_paise': room_known if room_complete else None,
        'service_collected_paise': service_known if service_complete else None,
        'total_collected_paise': room_known + service_known if complete else None,
        'known_recorded_room_payments_paise': room_known,
        'known_recorded_service_payments_paise': service_known,
        'known_recorded_collections_paise': room_known + service_known,
        'room_charges_paise': room_charges,
        'completed_service_charges_paise': service_charges,
        'outstanding_balance_paise': outstanding if complete else None,
        'credit_paise': credit if complete else None,
        'included_reservations': details, 'excluded_reservations': excluded,
        'orphan_service_ids': orphan_ids,
        'note': 'Read-only report. Charges cover included reservations, including future bookings; '
                'they are not earned revenue. Known collections may contain advances only. '
                'Null means unknown/incomplete, not zero. No payment recording or date filtering.',
    }


@router.get('/summary')
def revenue_summary(actor=Depends(admin_only)):
    with store_lock:
        reservations = read_records('reservations.json')
        services = read_records('services.json', allow_missing=True)
    try:
        return add_rupee_fields(
    calculate_revenue(reservations, services)
)
    except ValueError as exc:
        raise HTTPException(503, str(exc))
