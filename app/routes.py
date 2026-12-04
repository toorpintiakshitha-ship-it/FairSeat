from datetime import timedelta
from uuid import uuid4
from flask import render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from .extensions import db
from .models import User, Event, Hold, Booking, utcnow

def register_routes(app):
    @app.get("/")
    def home():
        events = Event.query.order_by(Event.created_at.desc()).all()
        return render_template("index.html", events=events)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower()
            password=request.form.get("password","")
            if not name or len(password)<8:
                flash("Enter your name and a password with at least 8 characters.", "error")
            elif User.query.filter_by(email=email).first():
                flash("That email is already registered.", "error")
            else:
                user=User(full_name=name,email=email); user.set_password(password)
                db.session.add(user); db.session.commit(); login_user(user)
                return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="Create account")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user=User.query.filter_by(email=request.form.get("email","").strip().lower()).first()
            if user and user.check_password(request.form.get("password","")):
                login_user(user); return redirect(url_for("dashboard"))
            flash("Email or password is incorrect.", "error")
        return render_template("auth.html", mode="Welcome back")

    @app.get("/logout")
    @login_required
    def logout():
        logout_user(); return redirect(url_for("home"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        holds=Hold.query.filter_by(user_id=current_user.id).order_by(Hold.created_at.desc()).all()
        bookings=Booking.query.filter_by(user_id=current_user.id).order_by(Booking.created_at.desc()).all()
        events=Event.query.order_by(Event.created_at.desc()).all()
        return render_template("dashboard.html", holds=holds, bookings=bookings, events=events)

    @app.route("/events/new", methods=["GET","POST"])
    @login_required
    def new_event():
        if request.method=="POST":
            try:
                capacity=int(request.form.get("capacity","0"))
                if capacity < 1: raise ValueError()
            except ValueError:
                flash("Capacity must be a positive whole number.", "error")
                return render_template("new_event.html")
            event=Event(name=request.form.get("name","").strip(), description=request.form.get("description","").strip(),
                        venue=request.form.get("venue","").strip(), capacity=capacity, created_by=current_user.id)
            if not event.name:
                flash("Event name is required.", "error")
            else:
                db.session.add(event); db.session.commit(); flash("Your event is live.", "success")
                return redirect(url_for("home"))
        return render_template("new_event.html")

    def expire_event_holds(event_id):
        """Release only holds whose status transition succeeds; safe against double release."""
        now=utcnow()
        expired=Hold.query.filter(Hold.event_id==event_id, Hold.status=="active", Hold.expires_at<=now).all()
        released=0
        for h in expired:
            changed=db.session.execute(update(Hold).where(Hold.id==h.id, Hold.status=="active", Hold.expires_at<=now).values(status="expired"))
            if changed.rowcount == 1: released += h.quantity
        if released:
            db.session.execute(update(Event).where(Event.id==event_id).values(reserved_seats=Event.reserved_seats-released))
        db.session.flush()

    @app.post("/events/<int:event_id>/hold")
    @login_required
    def create_hold(event_id):
        event=db.session.get(Event,event_id)
        if not event: return ("Event not found",404)
        try: quantity=int(request.form.get("quantity","1"))
        except ValueError: quantity=0
        if quantity < 1:
            flash("Choose at least one seat.", "error"); return redirect(url_for("home"))
        try:
            expire_event_holds(event_id)
            # Atomic database-level inventory reservation. Exactly one concurrent request can win the last seat.
            result=db.session.execute(update(Event).where(Event.id==event_id,
                Event.capacity-Event.reserved_seats >= quantity).values(reserved_seats=Event.reserved_seats+quantity))
            if result.rowcount != 1:
                db.session.rollback(); flash("Not enough seats remain. Refresh availability.", "error"); return redirect(url_for("home"))
            hold=Hold(user_id=current_user.id,event_id=event_id,quantity=quantity,
                      expires_at=utcnow()+timedelta(seconds=app.config["HOLD_TTL_SECONDS"]))
            db.session.add(hold); db.session.commit()
            flash(f"{quantity} seat(s) held for 2 minutes.", "success")
        except Exception:
            db.session.rollback(); raise
        return redirect(url_for("dashboard"))

    @app.post("/holds/<int:hold_id>/confirm")
    @login_required
    def confirm_hold(hold_id):
        key=request.form.get("idempotency_key","").strip()
        if not key: flash("Missing confirmation key.", "error"); return redirect(url_for("dashboard"))
        existing=Booking.query.filter_by(idempotency_key=key).first()
        if existing:
            if existing.user_id != current_user.id:
                return ("Forbidden",403)
            flash(f"Booking #{existing.id} already confirmed.", "success"); return redirect(url_for("dashboard"))
        hold=Hold.query.filter_by(id=hold_id,user_id=current_user.id).first()
        if not hold: return ("Not found",404)
        try:
            if hold.status!="active" or hold.expires_at<=utcnow():
                expire_event_holds(hold.event_id); db.session.commit()
                flash("This hold has expired. Please book again.", "error"); return redirect(url_for("dashboard"))
            changed=db.session.execute(update(Hold).where(Hold.id==hold.id,Hold.user_id==current_user.id,
                Hold.status=="active",Hold.expires_at>utcnow()).values(status="confirmed"))
            if changed.rowcount != 1:
                db.session.rollback(); flash("Hold is no longer active.", "error"); return redirect(url_for("dashboard"))
            booking=Booking(user_id=current_user.id,event_id=hold.event_id,hold_id=hold.id,
                            quantity=hold.quantity,idempotency_key=key)
            db.session.add(booking); db.session.commit()
            flash(f"Confirmed! Booking reference #{booking.id}.", "success")
        except IntegrityError:
            db.session.rollback()
            existing=Booking.query.filter_by(idempotency_key=key).first()
            if existing and existing.user_id==current_user.id:
                flash(f"Booking #{existing.id} already confirmed.", "success")
            else: flash("This confirmation key or hold has already been used.", "error")
        return redirect(url_for("dashboard"))

    @app.post("/holds/<int:hold_id>/cancel")
    @login_required
    def cancel_hold(hold_id):
        hold=Hold.query.filter_by(id=hold_id,user_id=current_user.id,status="active").first()
        if not hold: return ("Not found",404)
        changed=db.session.execute(update(Hold).where(Hold.id==hold.id,Hold.user_id==current_user.id,Hold.status=="active").values(status="cancelled"))
        if changed.rowcount==1:
            db.session.execute(update(Event).where(Event.id==hold.event_id).values(reserved_seats=Event.reserved_seats-hold.quantity))
            db.session.commit(); flash("Hold cancelled; seats released.", "success")
        else: db.session.rollback()
        return redirect(url_for("dashboard"))

    @app.post("/bookings/<int:booking_id>/cancel")
    @login_required
    def cancel_booking(booking_id):
        booking=Booking.query.filter_by(id=booking_id,user_id=current_user.id,status="confirmed").first()
        if not booking: return ("Not found",404)
        # Conditional state transition prevents two simultaneous cancel requests releasing seats twice.
        changed=db.session.execute(update(Booking).where(
            Booking.id==booking_id, Booking.user_id==current_user.id, Booking.status=="confirmed"
        ).values(status="cancelled"))
        if changed.rowcount == 1:
            db.session.execute(update(Event).where(Event.id==booking.event_id).values(
                reserved_seats=Event.reserved_seats-booking.quantity
            ))
            db.session.commit()
            flash("Booking cancelled; seats released.", "success")
        else:
            db.session.rollback()
            flash("This booking is no longer active.", "error")
        return redirect(url_for("dashboard"))
