"""Business template definitions (industry starter structures).

Each template only creates Business Builder lists — core POS data is never
modified. Used by app.templates.apply_template().
"""

TEMPLATES = {}

# --- Retail ----------------------------------------------------------------
TEMPLATES["retail"] = {
    "label": "Retail Shop",
    "description": "Stock orders, price changes and daily cash-up alongside "
                   "the built-in products and sales.",
    "lists": [
        {"name": "Stock Orders", "icon": "📥", "color": "#0ea5e9",
         "description": "Purchase requests to suppliers",
         "fields": [
             {"name": "Order Date", "ftype": "date"},
             {"name": "Supplier", "ftype": "relation",
              "settings": {"target": "suppliers"}},
             {"name": "Product", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Quantity", "ftype": "number"},
             {"name": "Status", "ftype": "dropdown",
              "settings": {"choices": ["Draft", "Ordered", "Received",
                                       "Cancelled"]}},
         ]},
        {"name": "Price Changes", "icon": "🏷️", "color": "#f59e0b",
         "description": "Log of sale-price updates",
         "fields": [
             {"name": "Product", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Old Price", "ftype": "currency"},
             {"name": "New Price", "ftype": "currency"},
             {"name": "Effective From", "ftype": "date"},
         ]},
        {"name": "Cash Ups", "icon": "🧮", "color": "#22c55e",
         "description": "End-of-day till counts",
         "fields": [
             {"name": "Date", "ftype": "date"},
             {"name": "Counted Cash", "ftype": "currency"},
             {"name": "Expected", "ftype": "currency"},
             {"name": "Difference", "ftype": "calculated",
              "formula": "Counted Cash - Expected"},
             {"name": "Notes", "ftype": "long_text"},
         ]},
    ],
}

# --- Restaurant --------------------------------------------------------------
TEMPLATES["restaurant"] = {
    "label": "Restaurant",
    "description": "Reservations, supplier deliveries and wastage log.",
    "lists": [
        {"name": "Reservations", "icon": "🍽️", "color": "#ef4444",
         "description": "Table bookings",
         "fields": [
             {"name": "Guest Name", "ftype": "text"},
             {"name": "Phone", "ftype": "phone"},
             {"name": "Date & Time", "ftype": "datetime"},
             {"name": "Party Size", "ftype": "number"},
             {"name": "Status", "ftype": "dropdown",
              "settings": {"choices": ["Booked", "Seated", "No-show",
                                       "Cancelled"]}},
         ]},
        {"name": "Deliveries", "icon": "🚚", "color": "#10b981",
         "description": "Incoming supplier deliveries",
         "fields": [
             {"name": "Supplier", "ftype": "relation",
              "settings": {"target": "suppliers"}},
             {"name": "Item", "ftype": "text"},
             {"name": "Qty", "ftype": "number"},
             {"name": "Delivered On", "ftype": "date"},
             {"name": "Invoice No", "ftype": "text"},
         ]},
        {"name": "Wastage Log", "icon": "🗑", "color": "#f97316",
         "description": "Track spoiled or wasted stock",
         "fields": [
             {"name": "Item", "ftype": "text"},
             {"name": "Qty", "ftype": "number"},
             {"name": "Reason", "ftype": "dropdown",
              "settings": {"choices": ["Spoiled", "Spillage",
                                       "Over-prepared", "Other"]}},
             {"name": "Estimated Cost", "ftype": "currency"},
             {"name": "Date", "ftype": "date"},
         ]},
    ],
}

# --- Pharmacy ---------------------------------------------------------------
TEMPLATES["pharmacy"] = {
    "label": "Pharmacy",
    "description": "Batch/expiry tracking and prescriptions.",
    "lists": [
        {"name": "Batches", "icon": "💊", "color": "#3b82f6",
         "description": "Medicine batches with expiry dates",
         "fields": [
             {"name": "Product", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Batch No", "ftype": "text"},
             {"name": "Expiry Date", "ftype": "date"},
             {"name": "Qty", "ftype": "number"},
             {"name": "Supplier", "ftype": "relation",
              "settings": {"target": "suppliers"}},
         ]},
        {"name": "Prescriptions", "icon": "📜", "color": "#8b5cf6",
         "description": "Dispensed prescriptions",
         "fields": [
             {"name": "Customer", "ftype": "relation",
              "settings": {"target": "customers"}},
             {"name": "Doctor", "ftype": "text"},
             {"name": "Medicine", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Dispensed On", "ftype": "date"},
             {"name": "Refill Due", "ftype": "date"},
         ]},
    ],
}

# --- Workshop / Repair --------------------------------------------------------
TEMPLATES["workshop"] = {
    "label": "Workshop / Repair",
    "description": "Repair jobs linked to customers, parts and final sales.",
    "lists": [
        {"name": "Repair Jobs", "icon": "🔧", "color": "#f59e0b",
         "description": "Devices in for repair",
         "fields": [
             {"name": "Job No", "ftype": "autonumber",
              "settings": {"prefix": "JOB-", "digits": 4}},
             {"name": "Customer", "ftype": "relation",
              "settings": {"target": "customers"}},
             {"name": "Device", "ftype": "text"},
             {"name": "Problem", "ftype": "long_text"},
             {"name": "Status", "ftype": "dropdown",
              "settings": {"choices": ["Intake", "Diagnosing",
                                       "Waiting Parts", "Repaired",
                                       "Delivered"]}},
             {"name": "Estimate", "ftype": "currency"},
             {"name": "Final Sale", "ftype": "relation",
              "settings": {"target": "sales"}},
         ]},
        {"name": "Job Parts", "icon": "⚙️", "color": "#64748b",
         "description": "Parts fitted per job",
         "fields": [
             {"name": "Job", "ftype": "relation",
              "settings": {"target": "cx_repair_jobs"}},
             {"name": "Part", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Qty", "ftype": "number"},
             {"name": "Fitted On", "ftype": "date"},
         ]},
    ],
}

# --- Services -----------------------------------------------------------------
TEMPLATES["services"] = {
    "label": "Service Business",
    "description": "Service contracts and staff visits.",
    "lists": [
        {"name": "Contracts", "icon": "📋", "color": "#2563eb",
         "description": "Client service contracts",
         "fields": [
             {"name": "Client", "ftype": "relation",
              "settings": {"target": "customers"}},
             {"name": "Service", "ftype": "text"},
             {"name": "Start", "ftype": "date"},
             {"name": "Renewal", "ftype": "date"},
             {"name": "Value", "ftype": "currency"},
             {"name": "Auto Renew", "ftype": "yesno"},
         ]},
        {"name": "Visits", "icon": "🚗", "color": "#14b8a6",
         "description": "Staff visits against contracts",
         "fields": [
             {"name": "Contract", "ftype": "relation",
              "settings": {"target": "cx_contracts"}},
             {"name": "Staff", "ftype": "relation",
              "settings": {"target": "users"}},
             {"name": "Visit Date", "ftype": "date"},
             {"name": "Hours", "ftype": "decimal"},
             {"name": "Notes", "ftype": "long_text"},
         ]},
    ],
}

# --- School -------------------------------------------------------------------
TEMPLATES["school"] = {
    "label": "School",
    "description": "Classes, students and fee payments.",
    "lists": [
        {"name": "Classes", "icon": "🏫", "color": "#6366f1",
         "description": "Classes and teachers",
         "fields": [
             {"name": "Name", "ftype": "text"},
             {"name": "Teacher", "ftype": "relation",
              "settings": {"target": "users"}},
             {"name": "Room", "ftype": "text"},
             {"name": "Monthly Fee", "ftype": "currency"},
         ]},
        {"name": "Students", "icon": "🎓", "color": "#3b82f6",
         "description": "Enrolled students",
         "fields": [
             {"name": "Name", "ftype": "text"},
             {"name": "Guardian", "ftype": "relation",
              "settings": {"target": "customers"}},
             {"name": "Class", "ftype": "relation",
              "settings": {"target": "cx_classes"}},
             {"name": "Admission Date", "ftype": "date"},
             {"name": "Active", "ftype": "yesno"},
         ]},
        {"name": "Fee Payments", "icon": "💰", "color": "#22c55e",
         "description": "Fee collection log",
         "fields": [
             {"name": "Student", "ftype": "relation",
              "settings": {"target": "cx_students"}},
             {"name": "Month", "ftype": "text"},
             {"name": "Amount", "ftype": "currency"},
             {"name": "Paid On", "ftype": "date"},
             {"name": "Receipt", "ftype": "relation",
              "settings": {"target": "sales"}},
         ]},
    ],
}

# --- Farm ----------------------------------------------------------------------
TEMPLATES["farm"] = {
    "label": "Farm",
    "description": "Plots, livestock and input purchases.",
    "lists": [
        {"name": "Plots", "icon": "🌾", "color": "#84cc16",
         "description": "Fields under cultivation",
         "fields": [
             {"name": "Name", "ftype": "text"},
             {"name": "Size (acres)", "ftype": "decimal"},
             {"name": "Crop", "ftype": "text"},
             {"name": "Planted On", "ftype": "date"},
             {"name": "Expected Harvest", "ftype": "date"},
         ]},
        {"name": "Livestock", "icon": "🐄", "color": "#a16207",
         "description": "Animals on the farm",
         "fields": [
             {"name": "Tag No", "ftype": "text"},
             {"name": "Type", "ftype": "dropdown",
              "settings": {"choices": ["Cattle", "Goat", "Sheep",
                                       "Poultry", "Other"]}},
             {"name": "Born On", "ftype": "date"},
             {"name": "Notes", "ftype": "long_text"},
         ]},
        {"name": "Input Purchases", "icon": "🧪", "color": "#0ea5e9",
         "description": "Seeds, fertiliser and chemicals",
         "fields": [
             {"name": "Item", "ftype": "text"},
             {"name": "Supplier", "ftype": "relation",
              "settings": {"target": "suppliers"}},
             {"name": "Cost", "ftype": "currency"},
             {"name": "Date", "ftype": "date"},
             {"name": "Used On Plot", "ftype": "relation",
              "settings": {"target": "cx_plots"}},
         ]},
    ],
}

# --- Wholesale -------------------------------------------------------------------
TEMPLATES["wholesale"] = {
    "label": "Wholesale",
    "description": "Bulk orders with auto totals and price tiers.",
    "lists": [
        {"name": "Bulk Orders", "icon": "📦", "color": "#0f766e",
         "description": "Case-level customer orders",
         "fields": [
             {"name": "Customer", "ftype": "relation",
              "settings": {"target": "customers"}},
             {"name": "Product", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Cases", "ftype": "number"},
             {"name": "Rate", "ftype": "currency"},
             {"name": "Order Value", "ftype": "calculated",
              "formula": "Cases * Rate"},
             {"name": "Delivery Date", "ftype": "date"},
         ]},
        {"name": "Price Tiers", "icon": "🎚️", "color": "#7c3aed",
         "description": "Special customer/product rates",
         "fields": [
             {"name": "Customer", "ftype": "relation",
              "settings": {"target": "customers"}},
             {"name": "Product", "ftype": "relation",
              "settings": {"target": "products"}},
             {"name": "Min Qty", "ftype": "number"},
             {"name": "Special Rate", "ftype": "currency"},
         ]},
    ],
}



