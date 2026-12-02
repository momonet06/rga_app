// Point d'entrée du bundle « motion » (version sans React de Framer Motion).
// Seules les fonctions réellement utilisées sont embarquées (tree-shaking).
import { animate, inView, stagger } from "motion";
window.Motion = { animate, inView, stagger };
