-- ============================================================================
-- Fichas EXPERTAS de cosmetología para angel_conocimiento (noviembre 2026)
-- ============================================================================
-- Qué es: base de conocimiento profesional de maquillaje/cosmetología para
-- Ángel (tipos de piel, piel madura, acabados, texturas, ingredientes activos,
-- teoría de color, técnica de aplicación y límites de seguridad).
-- Complementa (no reemplaza) las fichas de negocio de BD/angel_chat.sql.
--
-- Cómo aplicarla (local: servicio MariaDB-Angel, puerto 23307; hosting: phpMyAdmin):
--   mysql -P 23307 -u angel -p u417714339_Lovemakeupbd < BD/angel_conocimiento_experto.sql
--   (o pegarla en phpMyAdmin con la base u417714339_Lovemakeupbd seleccionada)
--   Luego SIEMPRE:  python seed.py conocimiento   (vectoriza con bge-m3)
--
-- Es RE-EJECUTABLE: cada ficha entra solo si su tema no existe todavía
-- (INSERT ... WHERE NOT EXISTS). No usa DELETE: el usuario 'angel' no tiene
-- ese permiso y no toca las fichas de negocio ya existentes.
-- ============================================================================

-- ---------------------------------------------------------------------------
-- PIEL MADURA / ANTI-EDAD (la más pedida en tienda)
-- ---------------------------------------------------------------------------

-- Núcleo del criterio: a más edad, base HUMECTANTE y acabado luminoso/satinado;
-- las bases secas (mate agresivo, polvo, mousse) se asientan en las arrugas.
INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Bases para piel madura', 'experto',
'Con la edad la piel pierde agua y aceite y las líneas de expresión se marcan más: las bases de acabado mate y las texturas secas (polvo, mousse) se asientan en los surcos y acentúan las arrugas. Para piel madura lo ideal es una base humectante, líquida o en sérum, con ácido hialurónico o glicerina y acabado luminoso o satinado, aplicada a toques con esponja húmeda sin arrastrar el producto.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Bases para piel madura');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Preparación de la piel madura antes del maquillaje', 'uso',
'Antes de maquillar piel madura conviene: limpieza suave, sérum o crema humectante con la piel todavía húmeda y primer hidratante o iluminador. La hidratación previa es lo que evita que la base se asiente en las líneas de expresión.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Preparación de la piel madura antes del maquillaje');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Polvos y piel madura', 'experto',
'Los polvos, sobre todo los compactos y de acabado mate, se acumulan en los surcos y endurecen las arrugas. En piel madura se evitan en toda la cara: solo zona T con pincel fino y muy poca cantidad si hay brillo, siempre en versión traslúcida.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Polvos y piel madura');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Corrector para ojeras en piel madura', 'experto',
'Las ojeras maduras se neutralizan con correctores cremosos e hidratantes en tono durazno o melocotón, aplicados en capa fina y difuminados a toques con el dedo o la esponja; las texturas secas o muy pigmentadas se agrietan en las arruguitas del ojo y delatan la edad.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Corrector para ojeras en piel madura');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Labiales para labios maduros o secos', 'experto',
'Los labiales mate resecan y se meten en las líneas de los labios. En labios secos o con arruguitas conviene exfoliar suavemente, hidratar con bálsamo y preferir labiales cremosos, satinados o en aceite, siempre con perfilador para que no se corran.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Labiales para labios maduros o secos');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Sombras y párpados maduros', 'experto',
'En párpados con líneas el secreto es primer de ojos y texturas cremosas o satinados suaves: el glitter y los polvos muy sueltos se van a las arruguitas. Tonos neutros difuminados y un toque de luz bajo la ceja levantan la mirada.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Sombras y párpados maduros');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Cejas según la edad', 'experto',
'Con la edad las cejas se adelgazan y el rostro se ve cansado: se rellenan con lápiz en trazos finos imitando vellos, peinando hacia arriba con gel. El tono debe ser fiel o un paso más claro que el cabello; el negro puro endurece las facciones.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Cejas según la edad');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Rubor: crema o polvo', 'experto',
'El rubor en crema se difumina sobre la base sin cargar textura y conviene en pieles secas o maduras; el polvo va mejor en piel grasa o cuando ya se selló la base con polvo. Se aplica en la parte alta del pómulo y se sube hacia la sien para levantar el rostro.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Rubor: crema o polvo');

-- ---------------------------------------------------------------------------
-- TIPOS DE PIEL (grasa, seca, mixta, sensible, acné)
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Bases para piel grasa', 'experto',
'La piel grasa pide bases oil-free, no comedogénicas, de acabado mate o natural y buena fijación, con primer matificante en zona T y polvo traslúcido solo donde brilla. Las fórmulas muy cremosas o con aceites se deslizan y se oxidan antes en este tipo de piel.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Bases para piel grasa');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Control de brillo durante el día', 'tip',
'Para el brillo de la zona T lo mejor son papelitos absorbentes o presionar con una esponja limpia (sin agregar producto) y luego un retoque de polvo en poca cantidad; poner capas gruesas de base para tapar el brillo termina agrietando el maquillaje.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Control de brillo durante el día');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Bases para piel seca o deshidratada', 'experto',
'En piel seca todo empieza por hidratar: crema con ácido hialurónico o ceramidas, primer hidratante y bases de acabado luminoso, en sérum o líquidas humectantes. Una exfoliación suave previa quita las células muertas que la base termina marcando; evita bases en polvo y polvos compactos en toda la cara.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Bases para piel seca o deshidratada');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Piel seca vs piel deshidratada', 'experto',
'No es lo mismo: la piel seca produce poco aceite y necesita cremas ricas; la deshidratada le falta agua y necesita ácido hialurónico y mucha hidratación, aunque presente brillo en la zona T. En ambas el maquillaje luce mejor si la piel se hidrata bien antes.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Piel seca vs piel deshidratada');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Maquillaje para piel mixta', 'experto',
'En piel mixta se trabaja por zonas: matificante y polvo solo en la zona T, hidratación y acabado luminoso en las mejillas. Las bases de acabado natural o satinado equilibran las dos áreas; una base muy mate reseca las mejillas y una muy luminosa intensifica el brillo.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Maquillaje para piel mixta');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Maquillaje para piel sensible o con rojeces', 'experto',
'En piel sensible convienen fórmulas hipoalergénicas, sin fragancia y sin alcohol, probando cada producto nuevo 24 horas detrás de la oreja o en el antebrazo. Un corrector verde neutraliza las rojeces antes de la base; nada de exfoliantes físicos ni brochas muy ásperas.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Maquillaje para piel sensible o con rojeces');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Maquillaje sobre piel con acné', 'experto',
'Con acné se usan productos no comedogénicos y se cubre el grano con corrector a toque, sin arrastrar, sellando con polvo fino solo en esa zona. Las brochas y esponjas deben lavarse con frecuencia; exprimir granos y dormir maquillada agrava el cuadro. Acné severo: primero el dermatólogo.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Maquillaje sobre piel con acné');

-- ---------------------------------------------------------------------------
-- TONO Y TEORÍA DE COLOR
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Subtonos de piel', 'experto',
'El subtono es el color bajo la piel: cálido si las venas de la muñeca se ven verdosas y el dorado te favorece; frío si se ven azuladas y los rosados te sientan bien; neutro si es una mezcla. La base debe compartir el subtono del cuello, no del dorso de la mano.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Subtonos de piel');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Teoría de color en correctores', 'uso',
'El corrector de color neutraliza el tono opuesto en la rueda cromática: verde calma rojeces y granos, durazno o naranja cubre ojeras moradas y manchas oscuras (ideal en piel trigueña), amarillo ilumina ojeras leves y lila contrarresta el tono amarillento. Después va la base y, encima, el corrector del tono exacto de la piel.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Teoría de color en correctores');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Por qué se oscurece (oxida) la base', 'experto',
'La base se oxida cuando el sebo y el pH de la piel alteran sus pigmentos horas después, sobre todo en piel grasa con clima caluroso. Ayuda limpiar y hidratar bien antes, usar primer matificante, fórmulas no oxidantes o probar un medio tono más claro.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Por qué se oscurece (oxida) la base');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Errores al elegir el tono de base', 'tip',
'Los errores típicos: comprar la base más clara "para verse más clara" (queda gris o ceniza), probarla en el dorso de la mano o bajo luz de almacén en vez de en la mandíbula con luz natural, y no considerar el subtono. La base correcta desaparece en la piel.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Errores al elegir el tono de base');

-- ---------------------------------------------------------------------------
-- ACABADOS Y TEXTURAS
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Acabados de base: mate, satinado y luminoso', 'experto',
'El acabado se elige por piel y edad: el mate controla el brillo y va con piel grasa o joven, pero por ser seco marca líneas; el luminoso o dewy da reflejo y va con piel seca o madura; el satinado o natural es el punto medio que funciona en casi todas las pieles.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Acabados de base: mate, satinado y luminoso');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Texturas de base y para qué sirve cada una', 'experto',
'Líquida: la más versátil, sirve a todas las pieles según su acabado. Crema: más cobertura y humectación, bien para piel seca o madura, aunque puede deslizar en piel grasa. Stick: retoques rápidos. En polvo o mousse: solo piel grasa y joven, porque marcan la textura. Base sérum: ligera y humectante.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Texturas de base y para qué sirve cada una');

-- ---------------------------------------------------------------------------
-- INGREDIENTES ACTIVOS
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Ácido hialurónico y humectantes', 'experto',
'El ácido hialurónico retiene agua en la piel y rellena visualmente las líneas finas; glicerina, pantenol y ceramidas hidratan y reparan la barrera. Son los ingredientes clave de los productos humectantes que convienen en piel seca, deshidratada y madura.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Ácido hialurónico y humectantes');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Niacinamida, vitamina C y retinol', 'experto',
'La vitamina C se usa de día: ilumina, ayuda contra las manchas y se acompaña siempre de protector solar. La niacinamida equilibra el sebo y favorece poros y manchas. El retinol es anti-edad y anti-acné, se usa de noche empezando dos veces por semana porque irrita al inicio; con ácidos o retinol, protector solar obligatorio.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Niacinamida, vitamina C y retinol');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Ácido salicílico y exfoliación', 'experto',
'El ácido salicílico (BHA) entra al poro y limpia el sebo acumulado: es el aliado de la piel grasa, con acné o puntos negros. Los exfoliantes físicos con partículas duras irritan y agravan acné, rojeces y manchas; en pieles sensibles mejor exfoliación química suave y espaciada.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Ácido salicílico y exfoliación');

-- ---------------------------------------------------------------------------
-- TÉCNICA Y RUTINA
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Orden de aplicación del maquillaje', 'uso',
'El orden clásico: limpiar, sérum o crema, protector solar, primer, base, corrector, polvo (opcional), cejas, ojos, rubor, contorno, labial y spray fijador. El skincare previo no es opcional: piel limpia e hidratada hace que el maquillaje dure más y no se agriete.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Orden de aplicación del maquillaje');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Primer de ojos', 'uso',
'El primer de ojos fija la sombra y evita que se corra, se acumule en el párpado o desaparezca, sobre todo en párpados con oleosidad o en clima caluroso; sin él, las sombras se pliegan en el párpado a pocas horas.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Primer de ojos');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Fijar el maquillaje en clima caluroso', 'tip',
'En clima caluroso como el de Barquisimeto: capas finas en vez de una gruesa, primer según el tipo de piel, polvo solo en zona T, spray fijador al final y retoques con papelitos absorbentes; máscara y labial waterproof resisten mejor el calor.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Fijar el maquillaje en clima caluroso');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Esponja o brocha para aplicar la base', 'uso',
'La esponja húmeda, presionando a toques, deja un acabado natural con poco producto y es la aliada de pieles secas o maduras; la brocha densa da más cobertura y conviene en piel grasa. La esponja absorbe producto: lavarla o cambiarla con frecuencia es clave.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Esponja o brocha para aplicar la base');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Errores comunes al maquillarse', 'tip',
'Los que más arruinan el maquillaje: aplicar mucho producto de una vez, arrastrar el corrector en lugar de presionar a toques, no difuminar bien, olvidar fijar y dormir con maquillaje; todos acortan la duración y maltratan la piel.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Errores comunes al maquillarse');

-- ---------------------------------------------------------------------------
-- MANCHAS Y PROTECCIÓN
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Manchas e hiperpigmentación', 'experto',
'Las manchas se disimulan con corrector un tono más claro que la base, presionado con esponja y sellado con polvo fino; a largo plazo ayudan la vitamina C, la niacinamida y sobre todo el protector solar diario, porque el sol oscurece las manchas. El melasma persistente se trata con dermatólogo.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Manchas e hiperpigmentación');

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Protector solar y maquillaje', 'uso',
'El protector solar es el primer paso del maquillaje de día: previene manchas, arrugas y flacidez; se aplica en cantidad generosa y el SPF de la base no lo sustituye. Para retocar sobre maquillaje hay protectores en aerosol o en compacto.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Protector solar y maquillaje');

-- ---------------------------------------------------------------------------
-- LÍMITES DE SEGURIDAD (Ángel no es médico)
-- ---------------------------------------------------------------------------

INSERT INTO angel_conocimiento (tema, tipo, contenido)
SELECT 'Cuándo consultar al dermatólogo', 'experto',
'Ángel acompaña con consejo cosmético, no sustituye al médico: ante acné severo o quístico, rosácea, dermatitis, alergias fuertes, reacciones repentinas o cambios en lunares lo correcto es consultar a un dermatólogo antes de cubrir con maquillaje.'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM angel_conocimiento WHERE tema = 'Cuándo consultar al dermatólogo');
