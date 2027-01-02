"""Staff page: repair bookings and support tickets. Run it on this computer only:

    streamlit run staff_app.py --server.address 127.0.0.1 --server.port 8502

Sign-in is one shared password from the environment (TECHCARE_STAFF_PASSWORD, at least 8 characters).
It does not show who changed a status. Do not put this page on a public address.
Customer text is always shown as plain text, never as HTML or Markdown.
"""
import hmac
import os
import time
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from sqlalchemy.exc import SQLAlchemyError

load_dotenv(Path(__file__).with_name(".env"))

from backend.db.connection import get_engine  # noqa: E402
from backend.tools.staff import (BOOKING_MOVES, BOOKING_STATUSES, TICKET_STATUSES, customer_name,  # noqa: E402
                                 get_booking, get_ticket, list_bookings, list_tickets, local_time,
                                 mask_contact, set_booking_status, set_ticket_status, split_contact)

MIN_PASSWORD_LENGTH = 8
MAX_WRONG_PASSWORDS = 5
ERRORS = {"not_found": "This item no longer exists.",
          "invalid_status": "That status is not valid.",
          "invalid_transition": "This booking is already final. Reload the page to see its status."}


@st.cache_resource
def engine():
    return get_engine()


def require_login() -> None:
    """Stop the page until the shared password is typed. No password in the environment: stay closed."""
    expected = os.getenv("TECHCARE_STAFF_PASSWORD", "")
    if len(expected) < MIN_PASSWORD_LENGTH:
        st.error(f"The staff password is not set. Put TECHCARE_STAFF_PASSWORD (at least "
                 f"{MIN_PASSWORD_LENGTH} characters) in .env, then restart this page.")
        st.stop()
    if st.session_state.get("staff_ok"):
        return
    wrong = st.session_state.get("wrong_passwords", 0)
    if wrong >= MAX_WRONG_PASSWORDS:
        st.error("Too many wrong passwords. Reload the page to try again.")
        st.stop()
    with st.form("staff_login"):
        typed = st.text_input("Staff password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        if hmac.compare_digest(typed.encode("utf-8"), expected.encode("utf-8")):
            st.session_state["staff_ok"] = True
            st.rerun()
        st.session_state["wrong_passwords"] = wrong + 1
        time.sleep(1)
        st.error("Wrong password.")
    st.stop()


def flash(kind: str, message: str) -> None:
    """Show this message after the next rerun."""
    st.session_state["flash"] = (kind, message)
    st.rerun()


def show_flash() -> None:
    kind, message = st.session_state.pop("flash", (None, None))
    if message:
        getattr(st, kind)(message)


def field(label: str, value: str | None, key: str, long: bool = False) -> None:
    """A read-only box. Text boxes show customer text as it is, with no HTML or Markdown."""
    if long:
        st.text_area(label, value or "", disabled=True, key=key, height=140)
    else:
        st.text_input(label, value or "", disabled=True, key=key)


def contact_columns(contact: str | None) -> dict[str, str]:
    """Name and masked phone as two columns, so an Arabic name cannot reorder the digits."""
    name, phone = split_contact(contact)
    return {"Name": mask_contact(name), "Phone (masked)": mask_contact(phone)}


def bookings_tab() -> None:
    choice = st.selectbox("Status", ["all", *BOOKING_STATUSES], key="booking_filter")
    rows = list_bookings(engine(), None if choice == "all" else choice)
    if not rows:
        st.info("No bookings.")
        return
    st.dataframe([{"ID": r.request_id, "Reference": r.reference, "Status": r.status,
                   "Appointment": local_time(r.starts_at), "Service": r.service_name,
                   "Device": r.device, **contact_columns(r.contact),
                   "Created": local_time(r.created_at)} for r in rows],
                 hide_index=True, width="stretch")
    ids = [r.request_id for r in rows]
    previous = st.session_state.get("booking_selected_id")
    picked = st.selectbox("Open a booking", ids, index=ids.index(previous) if previous in ids else 0,
                          key="booking_pick" if not st.session_state.get("booking_pick_version")
                          else f"booking_pick_{st.session_state['booking_pick_version']}",
                          format_func=lambda i: next(f"#{r.request_id}  {r.reference}  ({r.status})"
                                                     for r in rows if r.request_id == i))
    booking = get_booking(engine(), picked)
    if booking is None:
        st.warning(ERRORS["not_found"])
        return
    key = f"booking_{booking.request_id}"
    left, right = st.columns(2)
    with left:
        field("Reference", booking.reference, f"{key}_ref")
        field("Status", booking.status, f"{key}_status_{booking.status}")
        field("Appointment (store time)", local_time(booking.starts_at), f"{key}_when")
        field("Service", booking.service_name, f"{key}_service")
    with right:
        name, phone = split_contact(booking.contact)
        field("Customer", name, f"{key}_name")
        field("Phone", phone, f"{key}_phone")
        field("Device", booking.device, f"{key}_device")
        field("Created", local_time(booking.created_at), f"{key}_created")
    field("Problem", booking.issue, f"{key}_issue", long=True)

    if booking.status not in BOOKING_MOVES:
        st.caption("This booking is final. Its status cannot change.")
        return
    done, cancel = st.columns(2)
    if done.button("Mark as completed", key=f"{key}_done", width="stretch"):
        result = set_booking_status(engine(), booking.request_id, "completed")
        if result.ok:
            st.session_state["booking_selected_id"] = booking.request_id
            st.session_state["booking_pick_version"] = st.session_state.get("booking_pick_version", 0) + 1
        flash("success" if result.ok else "error",
              "Booking marked as completed." if result.ok else ERRORS[result.error])
    sure = cancel.checkbox("Yes, cancel this booking and free its time slot", key=f"{key}_sure")
    if cancel.button("Cancel booking", key=f"{key}_cancel", disabled=not sure, width="stretch"):
        result = set_booking_status(engine(), booking.request_id, "cancelled")
        if result.ok:
            st.session_state["booking_selected_id"] = booking.request_id
            st.session_state["booking_pick_version"] = st.session_state.get("booking_pick_version", 0) + 1
        flash("success" if result.ok else "error",
              "Booking cancelled. The time slot is free again." if result.ok else ERRORS[result.error])


def tickets_tab() -> None:
    choice = st.selectbox("Status", ["all", *TICKET_STATUSES], key="ticket_filter")
    rows = list_tickets(engine(), None if choice == "all" else choice)
    if not rows:
        st.info("No tickets.")
        return
    st.dataframe([{"ID": t.ticket_id, "Status": t.status, "Reason": t.reason,
                   "Customer": customer_name(t.summary), "Created": local_time(t.created_at),
                   "Updated": local_time(t.updated_at)} for t in rows],
                 hide_index=True, width="stretch")
    picked = st.selectbox("Open a ticket", [t.ticket_id for t in rows], key="ticket_pick",
                          format_func=lambda i: next(f"#{t.ticket_id}  {t.reason}  ({t.status})"
                                                     for t in rows if t.ticket_id == i))
    ticket = get_ticket(engine(), picked)
    if ticket is None:
        st.warning(ERRORS["not_found"])
        return
    key = f"ticket_{ticket.ticket_id}"
    field("Reason", ticket.reason, f"{key}_reason")
    field("Details", ticket.summary, f"{key}_summary", long=True)
    new = st.selectbox("Change status to", TICKET_STATUSES, index=TICKET_STATUSES.index(ticket.status),
                       key=f"{key}_new" if not st.session_state.get("ticket_status_version")
                       else f"{key}_new_{st.session_state['ticket_status_version']}")
    if st.button("Save status", key=f"{key}_save", disabled=new == ticket.status):
        result = set_ticket_status(engine(), ticket.ticket_id, new)
        if result.ok:
            st.session_state["ticket_status_version"] = st.session_state.get("ticket_status_version", 0) + 1
        flash("success" if result.ok else "error",
              f"Ticket #{ticket.ticket_id} is now {new}." if result.ok else ERRORS[result.error])


st.set_page_config(page_title="TechCare | Staff", page_icon="✦", layout="wide")
require_login()
st.title("TechCare staff")
st.caption("Fictional store. Test data only. One shared password: changes are not tied to a person.")
if st.sidebar.button("Sign out"):
    st.session_state.clear()
    st.rerun()
st.sidebar.button("Refresh", key="refresh", help="Load the newest bookings and tickets.")
show_flash()


def summary_counts() -> None:
    """Three numbers at the top, so staff see what needs work before opening a tab."""
    waiting = len(list_bookings(engine(), "confirmed"))
    new = len(list_tickets(engine(), "open"))
    working = len(list_tickets(engine(), "in_progress"))
    first, second, third = st.columns(3)
    first.metric("Bookings waiting (confirmed)", waiting)
    second.metric("Tickets open", new)
    third.metric("Tickets in progress", working)


try:
    summary_counts()
    bookings, tickets = st.tabs(["Repair bookings", "Support tickets"], key="staff_tabs", on_change="rerun")
    with bookings:
        bookings_tab()
    with tickets:
        tickets_tab()
except SQLAlchemyError:
    st.error("The database is not available. Check that MySQL is running, then reload.")
