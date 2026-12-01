const productos_destacados = [
    {
        id: 1,
        nombre: "Collar reflectante",
        descripcion: "Collar reflectante con funda impermeable compatible con AirTag",
        precio: 150,
        imagen: "img/productos/collar.png",
        calificacion: 5,
    },

    {
        id: 2,
        nombre: "Comedero inteligente",
        descripcion: "Comedero automatico inteligente para mascotas, con temporizador y recipiente de acero inoxidable",
        precio: 800,
        imagen: "img/productos/comedero.png",
        calificacion: 5,
    },

    {
        id: 3,
        nombre: "Cama para mascotas",
        precio: 800,
        imagen: "img/productos/cama.png",
        calificacion: 5,
    },

    {
        id: 4,
        nombre: "Guantes de baño",
        descripcion: "Guantes de silicona para baño de mascotas, con cerdas suaves para masajes",
        precio: 300,
        imagen: "img/productos/guantes.png",
        calificacion: 5,
    },

    {
        id: 5,
        nombre: "Corta uñas",
        descripcion: "Corta uñas para mascotas, con diseño ergonómico y seguro",
        precio: 250,
        imagen: "img/productos/corta unas.png",
        calificacion: 5,
    }
];
const productos_perros = [

    {
        id: 1,
        nombre: "Correa reflectante",
        descripcion: "Correa reflectante de nailon para perros",
        precio: 200,
        imagen: "img/productos/collar_reflenate_perro.png",
        calificacion: 5,
    },

    {
        id: 2,
        nombre: "Vaso dispensador",
        descripcion: "Juguete interactivo tipo vaso dispensador de comida para perros",
        precio: 300,
        imagen: "img/productos/juguete_comida_perro.png",
        calificacion: 4,
    },

    {
        id: 3,
        nombre: "Cama refrigerante",
        descripcion: "Cama refrigerante para perros, ideal para climas cálidos",
        precio: 1200,
        imagen: "img/productos/cama_perros.png",
        calificacion: 5,
    },

    {
        id: 4,
        nombre: "Juguete de dinosaurio",
        descripcion: "Juguete de dinosaurio de goma para perros, ideal para morder y jugar",
        precio: 150,
        imagen: "img/productos/juguete_dinosaurio.png",
        calificacion: 4,
    },

    {
        id: 5,
        nombre: "Manta para perros",
        descripcion: "Manta gruesa para mascotas de franela, algodón, lana y sherpa, ideal para casetas de perro",
        precio: 800,
        imagen: "img/productos/manta.png",
        calificacion: 4,
    }

];

const productos_gatos = [

    {
        id: 1,
        nombre: "Juguete electrico",
        descripcion: "Juguete eléctrico para mascotas con forma de camarón saltarín; juguete de peluche tipo langosta con carga USB, realista y divertido para gatos.",
        precio: 300,
        imagen: "img/productos/juguete_electrico_gato.png",
        calificacion: 5,
    },

    {
        id: 2,
        nombre: "Alfombrilla",
        descripcion: "Alfombrilla de doble capa para gatos",
        precio: 350,
        imagen: "img/productos/arenero .png",
        calificacion: 5,
    },

    {
        id: 3,
        nombre: "Cepillo de limpieza",
        descripcion: "Cepillo de limpieza para mascotas con función de vapor, ideal para eliminar el pelo suelto y mantener la piel saludable",
        precio: 250,
        imagen: "img/productos/cepillo_gato.png",
        calificacion: 5,
    },

    {
        id: 4,
        nombre: "Dispensador de agua",
        descripcion: "Dispensador de agua para gatos, con sistema de filtrado y mantenimiento fácil",
        precio: 700,
        imagen: "img/productos/dispensador.png",
        calificacion: 5,
    },

    {
        id: 5,
        nombre: "Juguete de aguacate",
        descripcion: "Juguete de aguacate con hierba gatera para gatos, juguete interactivo para limpieza dental, artículos para mascotas y mini juguete con hierba gatera.",
        precio: 200,
        imagen: "img/productos/aguacate.png",
        calificacion: 5,
    }
];

function generarEstrellas(calificacion, maxEstrellas = 5) {
    let estrellasHtml = '<div class="producto-estrellas">';
    const llenas = Math.round(calificacion);
    const vacias = maxEstrellas - llenas;
    for (let i = 0; i < llenas; i++) {

        estrellasHtml +=
            '<span class="estrella-llena">&#9733;</span>';
    }
    for (let i = 0; i < vacias; i++) {estrellasHtml +='<span class="estrella-vacia">&#9734;</span>';}
    estrellasHtml += '</div>';
    return estrellasHtml;
}
function mostrarProductos(productos, contenedor) {
    if (!contenedor) {return;
    }

    productos.forEach(producto => {
        const tarjeta = document.createElement("div");
        tarjeta.classList.add("producto-card");

        const htmlEstrellas =
            generarEstrellas(producto.calificacion);

        tarjeta.innerHTML = `
            <img src="${producto.imagen}" alt="${producto.nombre}">
            <h3>${producto.nombre}</h3>
            ${htmlEstrellas}
            <span>
                $${producto.precio} MXN
            </span>`;
        contenedor.appendChild(tarjeta);
    });
}
const contenedor = document.getElementById(
    "contenedor-productos"
);

mostrarProductos(
    productos_destacados,
    contenedor
);
const contenedorPerros = document.getElementById(
    "contenedor-productos-perros"
);

mostrarProductos(
    productos_perros,
    contenedorPerros
);
const contenedorPerrosDestacados = document.getElementById(
    "contenedor-productos-perros-destacados"
);

mostrarProductos(
    productos_perros,
    contenedorPerrosDestacados
);

const contenedorGatos = document.getElementById(
    "contenedor-productos-gatos"
);

mostrarProductos(
    productos_gatos,
    contenedorGatos
);

const mainBtn = document.querySelector(".main-btn");

if (mainBtn) {

    mainBtn.addEventListener("click", () => {

        window.location.href = "perros.html";

    });

}