-- CreateTable
CREATE TABLE "avx_users" (
    "id" SERIAL NOT NULL,
    "username" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "email" TEXT,
    "phone" TEXT,
    "password" TEXT NOT NULL,
    "is_active" BOOLEAN NOT NULL DEFAULT true,
    "max_session_count" INTEGER,
    "version" INTEGER NOT NULL DEFAULT 1,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL,

    CONSTRAINT "avx_users_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_user_settings" (
    "user_id" INTEGER NOT NULL,
    "dark" BOOLEAN NOT NULL DEFAULT false,
    "color" TEXT NOT NULL DEFAULT '#087d79',

    CONSTRAINT "avx_user_settings_pkey" PRIMARY KEY ("user_id")
);

-- CreateTable
CREATE TABLE "avx_settings" (
    "id" INTEGER NOT NULL,
    "max_session_count" INTEGER NOT NULL DEFAULT 3,

    CONSTRAINT "avx_settings_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_roles" (
    "id" SERIAL NOT NULL,
    "name" TEXT NOT NULL,
    "admin" BOOLEAN NOT NULL DEFAULT false,
    "version" INTEGER NOT NULL DEFAULT 1,

    CONSTRAINT "avx_roles_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_permission_categories" (
    "id" SERIAL NOT NULL,
    "name" TEXT NOT NULL,

    CONSTRAINT "avx_permission_categories_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_permissions" (
    "id" SERIAL NOT NULL,
    "code" TEXT NOT NULL,
    "category_id" INTEGER NOT NULL,

    CONSTRAINT "avx_permissions_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_user_role_mappings" (
    "id" SERIAL NOT NULL,
    "user_id" INTEGER NOT NULL,
    "role_id" INTEGER NOT NULL,

    CONSTRAINT "avx_user_role_mappings_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_role_permission_mappings" (
    "role_id" INTEGER NOT NULL,
    "permission_id" INTEGER NOT NULL,

    CONSTRAINT "avx_role_permission_mappings_pkey" PRIMARY KEY ("role_id","permission_id")
);

-- CreateTable
CREATE TABLE "avx_sessions" (
    "id" UUID NOT NULL,
    "user_id" INTEGER NOT NULL,
    "role_id" INTEGER NOT NULL,
    "refresh_token_hash" TEXT NOT NULL,
    "expires_at" TIMESTAMPTZ NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "revoked_at" TIMESTAMPTZ,
    "user_agent" TEXT NOT NULL,
    "ip" TEXT NOT NULL,

    CONSTRAINT "avx_sessions_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_login_history" (
    "id" SERIAL NOT NULL,
    "user_id" INTEGER,
    "action" TEXT NOT NULL,
    "ip" TEXT NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "avx_login_history_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_brokers" (
    "code" TEXT NOT NULL,
    "name" TEXT NOT NULL,

    CONSTRAINT "avx_brokers_pkey" PRIMARY KEY ("code")
);

-- CreateTable
CREATE TABLE "avx_broker_connections" (
    "id" SERIAL NOT NULL,
    "user_id" INTEGER NOT NULL,
    "code" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "client_id" TEXT,
    "status" TEXT NOT NULL DEFAULT 'SAVED',
    "revision" INTEGER NOT NULL DEFAULT 0,
    "credentials" TEXT,
    "session" TEXT,
    "expires_at" TIMESTAMPTZ,
    "checked_at" TIMESTAMPTZ,
    "latency" INTEGER,

    CONSTRAINT "avx_broker_connections_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "avx_broker_connection_logs" (
    "id" SERIAL NOT NULL,
    "connection_id" INTEGER NOT NULL,
    "message" TEXT NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "avx_broker_connection_logs_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "avx_users_username_key" ON "avx_users"("username");

-- CreateIndex
CREATE UNIQUE INDEX "avx_users_email_key" ON "avx_users"("email");

-- CreateIndex
CREATE UNIQUE INDEX "avx_roles_name_key" ON "avx_roles"("name");

-- CreateIndex
CREATE UNIQUE INDEX "avx_permission_categories_name_key" ON "avx_permission_categories"("name");

-- CreateIndex
CREATE UNIQUE INDEX "avx_permissions_code_key" ON "avx_permissions"("code");

-- CreateIndex
CREATE UNIQUE INDEX "avx_user_role_mappings_user_id_role_id_key" ON "avx_user_role_mappings"("user_id", "role_id");

-- CreateIndex
CREATE INDEX "avx_sessions_user_id_revoked_at_expires_at_idx" ON "avx_sessions"("user_id", "revoked_at", "expires_at");

-- CreateIndex
CREATE INDEX "avx_login_history_user_id_created_at_idx" ON "avx_login_history"("user_id", "created_at");

-- CreateIndex
CREATE UNIQUE INDEX "avx_broker_connections_user_id_name_key" ON "avx_broker_connections"("user_id", "name");

-- CreateIndex
CREATE INDEX "avx_broker_connection_logs_connection_id_created_at_idx" ON "avx_broker_connection_logs"("connection_id", "created_at");

-- AddForeignKey
ALTER TABLE "avx_user_settings" ADD CONSTRAINT "avx_user_settings_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "avx_users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_permissions" ADD CONSTRAINT "avx_permissions_category_id_fkey" FOREIGN KEY ("category_id") REFERENCES "avx_permission_categories"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_user_role_mappings" ADD CONSTRAINT "avx_user_role_mappings_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "avx_users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_user_role_mappings" ADD CONSTRAINT "avx_user_role_mappings_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "avx_roles"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_role_permission_mappings" ADD CONSTRAINT "avx_role_permission_mappings_role_id_fkey" FOREIGN KEY ("role_id") REFERENCES "avx_roles"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_role_permission_mappings" ADD CONSTRAINT "avx_role_permission_mappings_permission_id_fkey" FOREIGN KEY ("permission_id") REFERENCES "avx_permissions"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_sessions" ADD CONSTRAINT "avx_sessions_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "avx_users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_broker_connections" ADD CONSTRAINT "avx_broker_connections_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "avx_users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_broker_connections" ADD CONSTRAINT "avx_broker_connections_code_fkey" FOREIGN KEY ("code") REFERENCES "avx_brokers"("code") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "avx_broker_connection_logs" ADD CONSTRAINT "avx_broker_connection_logs_connection_id_fkey" FOREIGN KEY ("connection_id") REFERENCES "avx_broker_connections"("id") ON DELETE CASCADE ON UPDATE CASCADE;

