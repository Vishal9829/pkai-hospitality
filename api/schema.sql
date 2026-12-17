CREATE TABLE IF NOT EXISTS agents (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(150) NOT NULL,
  email VARCHAR(150) NOT NULL UNIQUE,
  referral_code VARCHAR(32) NOT NULL UNIQUE,
  commission_rate DECIMAL(5,2) NOT NULL DEFAULT 20.00,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS tenants (
  id INT AUTO_INCREMENT PRIMARY KEY,
  slug VARCHAR(64) NOT NULL UNIQUE,
  name VARCHAR(150) NOT NULL,
  google_review_url VARCHAR(500),
  whatsapp_webhook_url VARCHAR(500),
  agent_id INT NULL,
  plan_amount DECIMAL(10,2) NOT NULL DEFAULT 2999.00,
  room_floors_json JSON NULL,
  renewal_date DATE NULL,
  status ENUM('active','suspended') NOT NULL DEFAULT 'active',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_tenants_agent FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS nfc_tags (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  tag_slug VARCHAR(64) NOT NULL UNIQUE,
  mode ENUM('menu','checkin','review') NOT NULL DEFAULT 'menu',
  location_label VARCHAR(100) NOT NULL,
  CONSTRAINT fk_nfc_tenant FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS menu_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  category VARCHAR(80) NOT NULL,
  name VARCHAR(150) NOT NULL,
  description TEXT,
  price DECIMAL(10,2) NOT NULL,
  is_available TINYINT(1) NOT NULL DEFAULT 1,
  CONSTRAINT fk_menu_tenant FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS orders (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  location_label VARCHAR(100) NOT NULL,
  items_json JSON NOT NULL,
  total_amount DECIMAL(10,2) NOT NULL,
  payment_mode VARCHAR(64) NOT NULL DEFAULT 'Pay at Counter / Room Bill',
  guest_phone VARCHAR(30),
  status ENUM('pending','completed','cancelled') NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_orders_tenant FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS guest_logs (
  id INT AUTO_INCREMENT PRIMARY KEY,
  checkin_uuid VARCHAR(36) NOT NULL UNIQUE,
  tenant_id INT NOT NULL,
  room_or_tag VARCHAR(100),
  guest_name VARCHAR(150) NOT NULL,
  guest_phone VARCHAR(30) NOT NULL,
  guest_address TEXT,
  id_number_encrypted TEXT NOT NULL,
  consent_timestamp DATETIME NOT NULL,
  front_r2_key VARCHAR(255) NOT NULL,
  back_r2_key VARCHAR(255) NOT NULL,
  payment_status ENUM('pending','collected') NOT NULL DEFAULT 'pending',
  status ENUM('pending','verified','checked_out') NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_guest_tenant FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS review_feedback (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  rating TINYINT NOT NULL,
  comment TEXT,
  guest_contact VARCHAR(100),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_review_tenant FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS commissions (
  id INT AUTO_INCREMENT PRIMARY KEY,
  agent_id INT NOT NULL,
  tenant_id INT NOT NULL,
  commission_type ENUM('upfront','renewal') NOT NULL,
  amount DECIMAL(10,2) NOT NULL,
  status ENUM('pending','paid') NOT NULL DEFAULT 'pending',
  due_date DATE NOT NULL,
  paid_at DATETIME NULL,
  CONSTRAINT fk_comm_agent FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE,
  CONSTRAINT fk_comm_tenant FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Demo Seed (idempotent)
INSERT IGNORE INTO agents (id, name, email, referral_code, commission_rate)
VALUES (1, 'Aarav Mehta', 'aarav@pkai.in', 'AGENT20', 20.00);

INSERT IGNORE INTO tenants (id, slug, name, google_review_url, whatsapp_webhook_url, agent_id, plan_amount, renewal_date, status)
VALUES (1, 'royal-palace', 'Royal Palace Hotel & Dining', 'https://g.page/r/example-review-link/review', '', 1, 2999.00, DATE_ADD(CURDATE(), INTERVAL 25 DAY), 'active');

INSERT IGNORE INTO nfc_tags (tenant_id, tag_slug, mode, location_label) VALUES
  (1, 'table-01', 'menu', 'Table 01'),
  (1, 'room-204', 'checkin', 'Room 204'),
  (1, 'desk-rev', 'review', 'Reception Desk');

INSERT IGNORE INTO menu_items (id, tenant_id, category, name, description, price, is_available) VALUES
  (1, 1, 'Starters', 'Paneer Tikka', 'Char-grilled cottage cheese with mint chutney', 280.00, 1),
  (2, 1, 'Mains', 'Dal Tadka & Jeera Rice', 'Homestyle yellow lentils with cumin basmati rice', 320.00, 1),
  (3, 1, 'Beverages', 'Masala Chai', 'Freshly brewed spiced Indian tea', 80.00, 1),
  (4, 1, 'Desserts', 'Gulab Jamun (2 pcs)', 'Warm cardamom syrup dumplings', 120.00, 1);

INSERT IGNORE INTO commissions (id, agent_id, tenant_id, commission_type, amount, status, due_date, paid_at) VALUES
  (1, 1, 1, 'upfront', 1000.00, 'paid', CURDATE(), NOW()),
  (2, 1, 1, 'renewal', 599.80, 'pending', DATE_ADD(CURDATE(), INTERVAL 25 DAY), NULL);
