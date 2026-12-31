import { createPinia } from 'pinia';
import piniaPluginPersistedstate from 'pinia-plugin-persistedstate';

const pinia = createPinia();

pinia.use( piniaPluginPersistedstate ); // pinia 的持久化插件

export { pinia };