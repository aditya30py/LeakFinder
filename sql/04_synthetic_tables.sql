USE leakfinder;

DROP TABLE IF EXISTS billing_records;
DROP TABLE IF EXISTS discount_approvals;
DROP TABLE IF EXISTS refunds;
DROP TABLE IF EXISTS payment_attempts;
DROP TABLE IF EXISTS leak_labels;

CREATE TABLE billing_records (
    invoice_id       INT AUTO_INCREMENT PRIMARY KEY,
    order_id         CHAR(32) NOT NULL,
    invoiced_amount  DECIMAL(10,2),
    invoice_date     DATETIME,
    billing_status   VARCHAR(20),
    INDEX idx_billing_order (order_id)
);

CREATE TABLE discount_approvals (
    order_id         CHAR(32) PRIMARY KEY,
    discount_amount  DECIMAL(10,2),
    discount_pct     DECIMAL(5,2),
    approved_by      VARCHAR(20),
    approval_status  VARCHAR(20)
);

CREATE TABLE refunds (
    refund_id      INT AUTO_INCREMENT PRIMARY KEY,
    order_id       CHAR(32) NOT NULL,
    refund_amount  DECIMAL(10,2),
    refund_date    DATETIME,
    reason         VARCHAR(40),
    agent_id       VARCHAR(10),
    INDEX idx_refund_order (order_id)
);

CREATE TABLE payment_attempts (
    attempt_id      INT AUTO_INCREMENT PRIMARY KEY,
    order_id        CHAR(32) NOT NULL,
    attempt_status  VARCHAR(20),
    amount          DECIMAL(10,2),
    attempt_date    DATETIME,
    INDEX idx_attempt_order (order_id)
);

-- Answer key: used ONLY for evaluation, never by detection logic
CREATE TABLE leak_labels (
    order_id         CHAR(32) NOT NULL,
    leak_type        VARCHAR(30) NOT NULL,
    injected_amount  DECIMAL(10,2),
    PRIMARY KEY (order_id, leak_type)
);