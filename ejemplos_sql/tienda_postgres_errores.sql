-- Script de prueba PostgreSQL: Tienda online (4 tablas relacionadas + procedimiento + errores intencionales)

CREATE TABLE categorias (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(80) NOT NULL UNIQUE
);

CREATE TABLE clientes (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    ciudad VARCHAR(80),
    registrado_en TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE productos (
    id SERIAL PRIMARY KEY,
    categoria_id INT NOT NULL REFERENCES categorias(id),
    nombre VARCHR(120) NOT NULL, -- Error intencional 1: tipo mal escrito (VARCHR -> VARCHAR)
    precio NUMERIC(10, 2) NOT NULL CHECK (precio > 0)
);

CREATE TABLE pedidos (
    id SERIAL PRIMARY KEY,
    cliente_id INT NOT NULL REFERENCES cliente(id), -- Error intencional 2: tabla padre mal escrita (cliente -> clientes)
    producto_id INT NOT NULL REFERENCES productos(id),
    cantidad INT NOT NULL CHECK (cantidad > 0),
    estado VARCHAR(30) DEFAULT 'PENDIENTE'
    -- Error intencional 3: falta coma antes de fecha_pedido
    fecha_pedido TIMESTAMPTZ DEFAULT NOW()
);

CREATE OR REPLACE PROCEDURE aprobar_pedido(p_id INT)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE pedidos SET estado = 'APROBADO' WHERE id = p_id;
END;
$$;

CALL aprobar_pedido(1);

SELECT c.nombre AS cliente, c.ciudad, pr.nombre AS producto, cat.nombre AS categoria, p.cantidad, p.estado
FROM pedidos p
JOIN clientes c ON p.cliente_id = c.id
JOIN productos pr ON p.producto_id = pr.id
JOIN categorias cat ON pr.categoria_id = cat.id;
