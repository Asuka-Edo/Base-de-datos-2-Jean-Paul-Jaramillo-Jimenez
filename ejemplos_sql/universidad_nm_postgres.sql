-- Script de prueba PostgreSQL N:M: Plataforma Universitaria (relación muchos a muchos + error intencional)

CREATE TABLE departamentos (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE estudiantes (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    correo VARCHAR(120) UNIQUE NOT NULL,
    departamento_id INT REFERENCES departamentos(id)
);

CREATE TABLE cursos (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(20) UNIQUE NOT NULL,
    titulo VARCHAR(120) NOT NULL,
    creditos INT NOT NULL CHECK (creditos BETWEEN 1 AND 6)
);

CREATE TABLE inscripciones (
    estudiante_id INT NOT NULL REFERENCES estudiantes(id),
    curso_id INT NOT NULL REFERENCES cursos(id),
    periodo VARCHAR(20) NOT NULL,
    nota_final NUMERIC(4, 2)
    -- Error intencional: falta coma antes de PRIMARY KEY compuesta
    PRIMARY KEY (estudiante_id, curso_id)
);

SELECT e.nombre AS estudiante, d.nombre AS departamento, c.titulo AS curso, i.periodo, i.nota_final
FROM inscripciones i
JOIN estudiantes e ON i.estudiante_id = e.id
JOIN departamentos d ON e.departamento_id = d.id
JOIN cursos c ON i.curso_id = c.id;
