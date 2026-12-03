-- shop 业务库表结构（被分析的电商数据）
-- 只在 MySQL 数据卷为空时执行一次；改了表结构要 docker compose down -v 再启动
-- 维度表：provinces、categories、channels、products、users
-- 事实表：orders、order_items、daily_traffic

-- 声明客户端编码：容器里的 mysql 客户端默认用 latin1，不声明的话中文注释会存成乱码
SET NAMES utf8mb4;
USE shop;

-- ========== 维度表 ==========

CREATE TABLE provinces (
    id            TINYINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '省份 ID',
    province_name VARCHAR(20)      NOT NULL                COMMENT '省份名，如：浙江、广东',
    region        VARCHAR(10)      NOT NULL                COMMENT '所属大区，取值：华东、华北、华南、华中、西南、西北、东北',
    PRIMARY KEY (id),
    UNIQUE KEY uk_province_name (province_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '地区维度表，一行代表一个省份';

CREATE TABLE categories (
    id            SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '二级品类 ID',
    category_name VARCHAR(20)       NOT NULL                COMMENT '二级品类名，如：手机、耳机、冰箱',
    top_category  VARCHAR(20)       NOT NULL                COMMENT '所属一级品类，取值：手机数码、家用电器、服饰鞋包、美妆个护、食品生鲜',
    PRIMARY KEY (id),
    UNIQUE KEY uk_category_name (category_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '品类维度表，一行代表一个二级品类';

CREATE TABLE channels (
    id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '渠道 ID',
    channel_name VARCHAR(20)       NOT NULL                COMMENT '渠道名，取值：APP、小程序、抖音、PC',
    PRIMARY KEY (id),
    UNIQUE KEY uk_channel_name (channel_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '渠道维度表，一行代表一个渠道';

CREATE TABLE products (
    id            INT UNSIGNED      NOT NULL AUTO_INCREMENT COMMENT '商品 ID',
    product_name  VARCHAR(100)      NOT NULL                COMMENT '商品名',
    category_id   SMALLINT UNSIGNED NOT NULL                COMMENT '所属二级品类，关联 categories.id',
    current_price DECIMAL(10,2)     NOT NULL                COMMENT '当前售价，单位：元。历史成交价见 order_items.unit_price',
    listed_at     DATETIME          NOT NULL                COMMENT '上架时间，北京时间',
    PRIMARY KEY (id),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id) REFERENCES categories (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '商品表，一行代表一个商品';

CREATE TABLE users (
    id                  INT UNSIGNED      NOT NULL AUTO_INCREMENT COMMENT '用户 ID',
    user_name           VARCHAR(50)       NOT NULL                COMMENT '用户昵称，可能重名',
    registered_at       DATETIME          NOT NULL                COMMENT '注册时间，北京时间',
    register_channel_id SMALLINT UNSIGNED NOT NULL                COMMENT '注册渠道，关联 channels.id',
    current_province_id TINYINT UNSIGNED  NOT NULL                COMMENT '当前所在省份，关联 provinces.id。下单时的收货省份见 orders.ship_province_id',
    PRIMARY KEY (id),
    CONSTRAINT fk_users_register_channel FOREIGN KEY (register_channel_id) REFERENCES channels (id),
    CONSTRAINT fk_users_current_province FOREIGN KEY (current_province_id) REFERENCES provinces (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '用户表，一行代表一个用户';

-- ========== 事实表 ==========

CREATE TABLE orders (
    id               INT UNSIGNED      NOT NULL AUTO_INCREMENT COMMENT '订单 ID',
    user_id          INT UNSIGNED      NOT NULL                COMMENT '下单用户，关联 users.id',
    channel_id       SMALLINT UNSIGNED NOT NULL                COMMENT '下单渠道，关联 channels.id',
    ship_province_id TINYINT UNSIGNED  NOT NULL                COMMENT '下单时的收货省份，关联 provinces.id。按地区分析订单时用这个字段',
    status           VARCHAR(20)       NOT NULL                COMMENT '订单状态，取值：pending 待支付、paid 已支付、cancelled 已取消、refunded 已退款',
    ordered_at       DATETIME          NOT NULL                COMMENT '下单时间，北京时间。按月/按天统计订单数、GMV 时用这个字段',
    paid_at          DATETIME          NULL                    COMMENT '支付时间，北京时间，未支付的订单为空',
    goods_amount     DECIMAL(12,2)     NOT NULL                COMMENT '商品金额合计 = 各明细 quantity × unit_price 之和（已扣单品直降，未扣整单优惠），单位：元',
    discount_amount  DECIMAL(12,2)     NOT NULL DEFAULT 0      COMMENT '整单优惠金额，已按比例分摊到 order_items.allocated_discount，单位：元',
    paid_amount      DECIMAL(12,2)     NOT NULL                COMMENT '实付金额 = goods_amount - discount_amount = 各明细 paid_amount 之和，单位：元',
    PRIMARY KEY (id),
    CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT fk_orders_channel FOREIGN KEY (channel_id) REFERENCES channels (id),
    CONSTRAINT fk_orders_ship_province FOREIGN KEY (ship_province_id) REFERENCES provinces (id),
    INDEX idx_ordered_at (ordered_at),
    CONSTRAINT chk_orders_status CHECK (status IN ('pending', 'paid', 'cancelled', 'refunded')),
    CONSTRAINT chk_orders_paid_at CHECK (
        (status IN ('pending', 'cancelled') AND paid_at IS NULL)
        OR (status IN ('paid', 'refunded') AND paid_at IS NOT NULL)
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '订单表，一行代表一个订单';

CREATE TABLE order_items (
    id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '订单明细 ID',
    order_id           INT UNSIGNED  NOT NULL           COMMENT '所属订单，关联 orders.id',
    product_id         INT UNSIGNED  NOT NULL           COMMENT '购买的商品，关联 products.id',
    quantity           INT UNSIGNED  NOT NULL           COMMENT '购买数量',
    list_price         DECIMAL(10,2) NOT NULL           COMMENT '下单时的标价，单位：元。单品直降金额 = list_price - unit_price',
    unit_price         DECIMAL(10,2) NOT NULL           COMMENT '成交单价：已扣除单品直降，未扣除整单优惠，单位：元',
    allocated_discount DECIMAL(12,2) NOT NULL DEFAULT 0 COMMENT '分摊到本行的整单优惠，按金额比例分摊，尾差计入订单最后一行，单位：元',
    paid_amount        DECIMAL(12,2) NOT NULL           COMMENT '本行实付金额 = quantity × unit_price - allocated_discount，单位：元。按品类统计实付金额用这个字段',
    PRIMARY KEY (id),
    UNIQUE KEY uk_order_product (order_id, product_id),
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id) REFERENCES orders (id),
    CONSTRAINT fk_order_items_product FOREIGN KEY (product_id) REFERENCES products (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '订单明细表，一行代表订单中的一个商品';

CREATE TABLE daily_traffic (
    id          INT UNSIGNED      NOT NULL AUTO_INCREMENT COMMENT '记录 ID',
    stat_date   DATE              NOT NULL                COMMENT '统计日期，北京时间的自然日',
    channel_id  SMALLINT UNSIGNED NOT NULL                COMMENT '渠道，关联 channels.id',
    province_id TINYINT UNSIGNED  NOT NULL                COMMENT '访问者所在省份，关联 provinces.id。本项目假设访问省份与收货省份一致，可与 orders.ship_province_id 直接对比计算转化率',
    category_id SMALLINT UNSIGNED NOT NULL                COMMENT '访问的二级品类，关联 categories.id',
    sessions    INT UNSIGNED      NOT NULL                COMMENT '会话数（访问次数）',
    PRIMARY KEY (id),
    UNIQUE KEY uk_date_dims (stat_date, channel_id, province_id, category_id),
    CONSTRAINT fk_daily_traffic_channel  FOREIGN KEY (channel_id)  REFERENCES channels (id),
    CONSTRAINT fk_daily_traffic_province FOREIGN KEY (province_id) REFERENCES provinces (id),
    CONSTRAINT fk_daily_traffic_category FOREIGN KEY (category_id) REFERENCES categories (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci
  COMMENT = '日流量表，一行代表某一天某渠道某省份某品类的访问量';
