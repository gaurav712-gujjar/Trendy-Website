from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import pymysql
import pymysql.cursors
import os
from datetime import datetime

app = Flask(__name__)
CORS(app)

# Database configuration - CHANGE YOUR PASSWORD HERE
DB = dict(
    host='localhost',
    user='root',
    password='1234',  # CHANGE THIS to your MySQL password
    database='zara_db',
    cursorclass=pymysql.cursors.DictCursor
)

def get_db():
    return pymysql.connect(**DB)

@app.route('/')
def index():
    return send_from_directory(os.path.dirname(__file__), 'index.html')

# Test endpoint
@app.route('/api/test')
def test():
    return jsonify({"message": "Backend is working!", "status": "ok"})

# Products list
@app.route('/api/products/')
def get_products():
    try:
        cat = request.args.get('category', '')
        search = request.args.get('search', '')
        
        sql = """SELECT p.id, p.name, c.name AS category_name, p.price, p.original_price,
                 p.stock_qty, p.image_url, p.rating, p.review_count, p.color, p.is_new
                 FROM products p 
                 JOIN categories c ON c.id = p.category_id 
                 WHERE 1=1"""
        params = []
        
        if cat and cat != 'All':
            sql += " AND c.name = %s"
            params.append(cat)
        if search:
            sql += " AND p.name LIKE %s"
            params.append(f"%{search}%")
        
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                products = cur.fetchall()
        
        # Convert Decimal to float for JSON serialization
        for product in products:
            if 'price' in product and product['price']:
                product['price'] = float(product['price'])
            if 'original_price' in product and product['original_price']:
                product['original_price'] = float(product['original_price'])
        
        return jsonify(products)
    except Exception as e:
        print(f"Error in get_products: {e}")
        return jsonify({"error": str(e)}), 500

# Single product
@app.route('/api/products/<int:pid>')
def get_product(pid):
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT p.*, c.name AS category_name
                               FROM products p 
                               JOIN categories c ON c.id = p.category_id
                               WHERE p.id = %s""", (pid,))
                product = cur.fetchone()
                
                if not product:
                    return jsonify({"error": "Product not found"}), 404
                
                # Convert Decimal to float
                if 'price' in product and product['price']:
                    product['price'] = float(product['price'])
                if 'original_price' in product and product['original_price']:
                    product['original_price'] = float(product['original_price'])
                
                # Get suggestions
                cur.execute("""SELECT p2.id, p2.name, p2.price, p2.image_url, p2.rating
                               FROM products p2 
                               JOIN categories c2 ON c2.id = p2.category_id
                               WHERE c2.name = %s AND p2.id != %s 
                               LIMIT 4""", (product['category_name'], pid))
                suggestions = cur.fetchall()
                for s in suggestions:
                    if 'price' in s and s['price']:
                        s['price'] = float(s['price'])
                product['suggestions'] = suggestions
        
        return jsonify(product)
    except Exception as e:
        print(f"Error in get_product: {e}")
        return jsonify({"error": str(e)}), 500

# Cart storage (in-memory)
carts = {}

@app.route('/api/cart/<int:customer_id>', methods=['GET'])
def get_cart(customer_id):
    try:
        cart_items = carts.get(customer_id, [])
        with get_db() as conn:
            with conn.cursor() as cur:
                for item in cart_items:
                    cur.execute("SELECT id, name, price, image_url, stock_qty FROM products WHERE id = %s", (item['product_id'],))
                    product = cur.fetchone()
                    if product:
                        product['price'] = float(product['price'])
                        item['product'] = product
                        item['subtotal'] = product['price'] * item['quantity']
        return jsonify({"items": cart_items, "total": sum(item.get('subtotal', 0) for item in cart_items)})
    except Exception as e:
        print(f"Error in get_cart: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/cart/<int:customer_id>', methods=['POST'])
def add_to_cart(customer_id):
    try:
        data = request.json
        product_id = data.get('product_id')
        size = data.get('size', 'M')
        quantity = data.get('quantity', 1)
        
        if customer_id not in carts:
            carts[customer_id] = []
        
        # Check if item exists
        for item in carts[customer_id]:
            if item['product_id'] == product_id and item['size'] == size:
                item['quantity'] += quantity
                return jsonify({"success": True, "message": "Quantity updated"})
        
        carts[customer_id].append({
            'product_id': product_id,
            'size': size,
            'quantity': quantity
        })
        return jsonify({"success": True, "message": "Added to cart"})
    except Exception as e:
        print(f"Error in add_to_cart: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/cart/<int:customer_id>/<int:product_id>', methods=['DELETE'])
def remove_from_cart(customer_id, product_id):
    try:
        size = request.args.get('size', 'M')
        if customer_id in carts:
            carts[customer_id] = [item for item in carts[customer_id] 
                                 if not (item['product_id'] == product_id and item['size'] == size)]
        return jsonify({"success": True})
    except Exception as e:
        print(f"Error in remove_from_cart: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/cart/<int:customer_id>/update', methods=['PUT'])
def update_cart_quantity(customer_id):
    try:
        data = request.json
        product_id = data.get('product_id')
        size = data.get('size')
        quantity = data.get('quantity')
        
        if customer_id in carts:
            for item in carts[customer_id]:
                if item['product_id'] == product_id and item['size'] == size:
                    if quantity <= 0:
                        carts[customer_id].remove(item)
                    else:
                        item['quantity'] = quantity
                    break
        return jsonify({"success": True})
    except Exception as e:
        print(f"Error in update_cart_quantity: {e}")
        return jsonify({"error": str(e)}), 500

# Orders
@app.route('/api/orders/', methods=['GET'])
def get_orders():
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT o.id, cu.name AS customer_name, cu.city,
                               o.total_amount, o.order_date, o.status
                               FROM orders o 
                               JOIN customers cu ON cu.id = o.customer_id
                               ORDER BY o.order_date DESC""")
                orders = cur.fetchall()
                
                for order in orders:
                    order['total_amount'] = float(order['total_amount'])
                    cur.execute("""SELECT p.name AS product_name, p.image_url, oi.size, oi.quantity
                                   FROM order_items oi 
                                   JOIN products p ON p.id = oi.product_id
                                   WHERE oi.order_id = %s""", (order['id'],))
                    items = cur.fetchall()
                    for item in items:
                        if 'quantity' not in item or item['quantity'] is None:
                            item['quantity'] = 1
                    order['items'] = items
                    order['order_date'] = str(order['order_date'])
        
        return jsonify(orders)
    except Exception as e:
        print(f"Error in get_orders: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/orders/', methods=['POST'])
def create_order():
    try:
        data = request.json
        customer_id = data.get('customer_id')
        cart_items = data.get('items', [])
        
        if not cart_items:
            return jsonify({"error": "Cart is empty"}), 400
        
        with get_db() as conn:
            with conn.cursor() as cur:
                # Get next order number
                cur.execute("SELECT COUNT(*) as cnt FROM orders")
                count = cur.fetchone()['cnt']
                order_id = f"ZR{2000 + count + 1}"
                
                # Calculate total (ensure all are numbers)
                total = 0
                for item in cart_items:
                    price = float(item['price'])
                    quantity = int(item['quantity'])
                    total += price * quantity
                
                # Create order
                cur.execute("""
                    INSERT INTO orders (id, customer_id, total_amount, order_date, status)
                    VALUES (%s, %s, %s, %s, %s)
                """, (order_id, customer_id, total, datetime.now(), 'Processing'))
                
                # Add order items
                for item in cart_items:
                    price = float(item['price'])
                    quantity = int(item['quantity'])
                    cur.execute("""
                        INSERT INTO order_items (order_id, product_id, price, size, quantity)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (order_id, item['product_id'], price, item['size'], quantity))
                    
                    # Update stock
                    cur.execute("""
                        UPDATE products SET stock_qty = stock_qty - %s 
                        WHERE id = %s AND stock_qty >= %s
                    """, (quantity, item['product_id'], quantity))
                
                conn.commit()
                
                # Clear cart
                if customer_id in carts:
                    carts[customer_id] = []
        
        return jsonify({"success": True, "order_id": order_id})
    except Exception as e:
        print(f"Error in create_order: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/orders/<order_id>/status', methods=['PUT'])
def update_order_status(order_id):
    try:
        data = request.json
        new_status = data.get('status')
        
        with get_db() as conn:
            with conn.cursor() as cur:
                # Get order items to restore stock
                cur.execute("""
                    SELECT oi.product_id, oi.quantity, o.status as old_status
                    FROM orders o 
                    JOIN order_items oi ON oi.order_id = o.id
                    WHERE o.id = %s
                """, (order_id,))
                items = cur.fetchall()
                
                if items:
                    old_status = items[0]['old_status']
                    
                    # Update order status
                    cur.execute("UPDATE orders SET status = %s WHERE id = %s", (new_status, order_id))
                    
                    # Restore stock if cancelling or returning
                    if new_status in ['Cancelled', 'Returned'] and old_status not in ['Cancelled', 'Returned']:
                        for item in items:
                            quantity = int(item['quantity']) if item['quantity'] else 1
                            cur.execute("UPDATE products SET stock_qty = stock_qty + %s WHERE id = %s", 
                                      (quantity, item['product_id']))
                    
                    conn.commit()
        
        return jsonify({"success": True, "message": f"Order {new_status}"})
    except Exception as e:
        print(f"Error in update_order_status: {e}")
        return jsonify({"error": str(e)}), 500

# Analytics
@app.route('/api/analytics/summary')
def analytics_summary():
    try:
        with get_db() as conn:
            with conn.cursor() as cur:
                # Basic KPIs
                cur.execute("""SELECT 
                               SUM(CASE WHEN status NOT IN ('Cancelled', 'Returned') THEN total_amount ELSE 0 END) AS total_revenue,
                               COUNT(CASE WHEN status NOT IN ('Cancelled', 'Returned') THEN 1 END) AS total_orders,
                               AVG(CASE WHEN status NOT IN ('Cancelled', 'Returned') THEN total_amount END) AS avg_order
                               FROM orders""")
                kpis = cur.fetchone()
                
                cur.execute("SELECT COUNT(*) AS total_customers FROM customers")
                kpis['total_customers'] = cur.fetchone()['total_customers']
                
                cur.execute("SELECT COUNT(*) AS total_products FROM products")
                kpis['total_products'] = cur.fetchone()['total_products']
                
                # Cancelled/Returned stats
                cur.execute("""SELECT 
                               COUNT(CASE WHEN status = 'Cancelled' THEN 1 END) as cancelled_orders,
                               COUNT(CASE WHEN status = 'Returned' THEN 1 END) as returned_orders,
                               SUM(CASE WHEN status = 'Cancelled' THEN total_amount ELSE 0 END) as cancelled_amount,
                               SUM(CASE WHEN status = 'Returned' THEN total_amount ELSE 0 END) as returned_amount
                               FROM orders""")
                rc = cur.fetchone()
                
                # Convert to proper types
                kpis = {
                    'total_revenue': float(kpis['total_revenue'] or 0),
                    'total_orders': int(kpis['total_orders'] or 0),
                    'avg_order': float(kpis['avg_order'] or 0),
                    'total_customers': int(kpis['total_customers'] or 0),
                    'total_products': int(kpis['total_products'] or 0),
                    'cancelled_orders': int(rc['cancelled_orders'] or 0),
                    'returned_orders': int(rc['returned_orders'] or 0),
                    'cancelled_amount': float(rc['cancelled_amount'] or 0),
                    'returned_amount': float(rc['returned_amount'] or 0)
                }
                
                # Top products
                cur.execute("""SELECT p.name, SUM(oi.price * oi.quantity) AS revenue, SUM(oi.quantity) as units_sold
                               FROM order_items oi
                               JOIN products p ON p.id = oi.product_id 
                               JOIN orders o ON o.id = oi.order_id
                               WHERE o.status NOT IN ('Cancelled', 'Returned')
                               GROUP BY p.id, p.name 
                               ORDER BY revenue DESC LIMIT 10""")
                top_products = []
                for r in cur.fetchall():
                    top_products.append({
                        'name': r['name'],
                        'revenue': float(r['revenue'] or 0),
                        'units': int(r['units_sold'] or 0)
                    })
                
                # Category sales
                cur.execute("""SELECT c.name AS category, SUM(oi.price * oi.quantity) AS revenue
                               FROM order_items oi
                               JOIN products p ON p.id = oi.product_id 
                               JOIN categories c ON c.id = p.category_id
                               JOIN orders o ON o.id = oi.order_id
                               WHERE o.status NOT IN ('Cancelled', 'Returned')
                               GROUP BY c.id, c.name ORDER BY revenue DESC""")
                category_sales = []
                for r in cur.fetchall():
                    category_sales.append({
                        'category': r['category'],
                        'revenue': float(r['revenue'] or 0)
                    })
                
                # Stock status
                cur.execute("""SELECT 
                               SUM(CASE WHEN stock_qty > 10 THEN 1 ELSE 0 END) AS in_stock,
                               SUM(CASE WHEN stock_qty > 0 AND stock_qty <= 10 THEN 1 ELSE 0 END) AS low_stock,
                               SUM(CASE WHEN stock_qty = 0 THEN 1 ELSE 0 END) AS out_of_stock
                               FROM products""")
                stock = cur.fetchone()
                stock_status = {
                    'in_stock': int(stock['in_stock'] or 0),
                    'low_stock': int(stock['low_stock'] or 0),
                    'out_of_stock': int(stock['out_of_stock'] or 0)
                }
                
                # Monthly trend
                cur.execute("""SELECT 
                               DATE_FORMAT(order_date, '%%Y-%%m') AS month,
                               COUNT(CASE WHEN status NOT IN ('Cancelled', 'Returned') THEN 1 END) AS orders,
                               SUM(CASE WHEN status NOT IN ('Cancelled', 'Returned') THEN total_amount ELSE 0 END) AS revenue
                               FROM orders 
                               GROUP BY month 
                               ORDER BY month DESC LIMIT 6""")
                monthly = cur.fetchall()
                monthly_trend = []
                for r in reversed(monthly):
                    monthly_trend.append({
                        'month': r['month'][5:7] if r['month'] else '',
                        'orders': int(r['orders'] or 0),
                        'revenue': float(r['revenue'] or 0)
                    })
        
        return jsonify({
            'kpis': kpis,
            'topProducts': top_products,
            'categorySales': category_sales,
            'stockStatus': stock_status,
            'monthlyTrend': monthly_trend
        })
    except Exception as e:
        print(f"Error in analytics_summary: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
   app.run(debug=True, host='0.0.0.0', port=5000)