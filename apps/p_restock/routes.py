from flask import render_template, request, redirect, url_for, flash, session
from apps.p_restock import blueprint
from mysql.connector import Error
from apps import get_db_connection
import logging
from werkzeug.utils import secure_filename
from datetime import datetime
import os
import random
import re
from jinja2 import TemplateNotFound
import pytz

def get_kampala_time():
    kampala = pytz.timezone("Africa/Kampala")
    return datetime.now(kampala)


# Route for the 'products' restock page
@blueprint.route('/p_restock')
def p_restock():
    """Renders the 'products' restock page."""
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute('''
            SELECT 
                p.*, 
                p.name AS product_name,
                c.name AS category_name, 
                f.name AS farm_name,
                (p.quantity * p.price) AS total_price
            FROM product_list p
            JOIN category_list c ON p.category_id = c.CategoryID
            LEFT JOIN farm_list f ON p.farm_id = f.farm_id
            ORDER BY p.name
        ''')
        products = cursor.fetchall()

    except Error as e:
        logging.exception("Database error while fetching products for restock.")
        flash("An error occurred while fetching products.", "error")
        return render_template('home/page-500.html'), 500

    finally:
        cursor.close()
        connection.close()

    return render_template(
        'p_restock/p_restock.html',
        products=products,
        segment='p_restock'
    )



# Route to restock product
@blueprint.route('/restock_item', methods=['GET', 'POST'])
def restock_item():
    if request.method != 'POST':
        return redirect(url_for('p_restock_blueprint.p_restock'))

    if 'id' not in session:
        flash("You must be logged in to adjust product quantities.", "danger")
        return redirect(url_for('authentication_blueprint.login'))

    if session.get('role') != 'super_admin':
        flash("Only super admins can adjust product quantities.", "danger")
        return redirect(url_for('p_restock_blueprint.p_restock'))

    sku = (request.form.get('sku') or '').strip()
    quantity_value = request.form.get('quantity', '')

    try:
        quantity = int(quantity_value)
    except (TypeError, ValueError):
        quantity = 0

    if not sku or quantity == 0:
        flash("Enter a valid product and a non-zero quantity change.", "danger")
        return redirect(url_for('p_restock_blueprint.p_restock'))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            'SELECT ProductID, quantity FROM product_list WHERE sku = %s FOR UPDATE',
            (sku,)
        )
        product = cursor.fetchone()

        if not product:
            connection.rollback()
            flash(f"Product with SKU {sku} does not exist.", "danger")
            return redirect(url_for('p_restock_blueprint.p_restock'))

        current_quantity = product['quantity']
        if quantity < 0 and abs(quantity) > current_quantity:
            connection.rollback()
            flash(
                f"Cannot reduce {sku} by {abs(quantity)}; only {current_quantity} in stock.",
                "danger"
            )
            return redirect(url_for('p_restock_blueprint.p_restock'))

        new_quantity = current_quantity + quantity
        cursor.execute(
            'UPDATE product_list SET quantity = %s WHERE ProductID = %s',
            (new_quantity, product['ProductID'])
        )
        cursor.execute("""
            INSERT INTO inventory_logs (product_id, quantity_change, reason, log_date, user_id)
            VALUES (%s, %s, %s, NOW(), %s)
        """, (
            product['ProductID'],
            quantity,
            'restock' if quantity > 0 else 'stock reduction',
            session['id']
        ))
        connection.commit()

        if quantity > 0:
            flash(
                f"Stock for SKU {sku} increased by {quantity}. New quantity: {new_quantity}.",
                "success"
            )
        else:
            flash(
                f"Stock for SKU {sku} reduced by {abs(quantity)}. New quantity: {new_quantity}.",
                "success"
            )
    except Error:
        if connection:
            connection.rollback()
        logging.exception("Database error while adjusting product quantity.")
        flash("An error occurred while adjusting the product quantity.", "danger")
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

    return redirect(url_for('p_restock_blueprint.p_restock'))


# Route to handle template rendering
@blueprint.route('/<template>')
def route_template(template):
    try:
        if not template.endswith('.html'):
            template += '.html'

        # Detect the current page
        segment = get_segment(request)

        # Serve the file from app/templates/home/FILE.html
        return render_template(f"home/{template}", segment=segment)

    except TemplateNotFound:
        return render_template('home/page-404.html'), 404

    except Exception as e:
        logging.error(f"Error rendering template: {e}")
        return render_template('home/page-500.html'), 500


# Helper function to extract the current page name from request
def get_segment(request):
    try:
        segment = request.path.split('/')[-1]
        return segment if segment else 'p_restock'
    except Exception as e:
        logging.error(f"Error extracting segment: {e}")
        return None


