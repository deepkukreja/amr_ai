export const amrExterior = Object.values(import.meta.glob('./local-assets/amr-100-homepage.glb', {
  eager: true, query: '?url', import: 'default',
}))[0];
