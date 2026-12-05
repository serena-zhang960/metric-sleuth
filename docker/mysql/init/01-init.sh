#!/bin/bash
# MySQL 首次初始化时自动执行（只在数据卷为空时运行一次）
# 改了这个脚本后，要 docker compose down -v 清空数据卷再启动才会生效
# 按最小权限原则建库建账号：
#   shop   业务库（被分析的电商数据）  agent_ro 只读，给 Agent 执行生成的 SQL
#   sleuth 系统库（会话、任务、执行记录） app_rw  读写，给程序自身使用
#   shop   业务库                      seed_rw  增删改查，给数据生成脚本写入模拟数据（不能建表删表）
#   root   管理用（只用于初始化，不给任何程序使用）
set -e

mysql -uroot -p"${MYSQL_ROOT_PASSWORD}" <<EOSQL
CREATE DATABASE IF NOT EXISTS shop   CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS sleuth CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'agent_ro'@'%' IDENTIFIED BY '${AGENT_RO_PASSWORD}';
GRANT SELECT ON shop.* TO 'agent_ro'@'%';

CREATE USER IF NOT EXISTS 'app_rw'@'%' IDENTIFIED BY '${APP_RW_PASSWORD}';
GRANT ALL PRIVILEGES ON sleuth.* TO 'app_rw'@'%';

CREATE USER IF NOT EXISTS 'seed_rw'@'%' IDENTIFIED BY '${SEED_RW_PASSWORD}';
GRANT SELECT, INSERT, UPDATE, DELETE ON shop.* TO 'seed_rw'@'%';
EOSQL
