import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { fileURLToPath, URL } from "node:url";
import AutoImport from "unplugin-auto-import/vite";
import UnoCss from "unocss/vite"

// https://vitejs.dev/config/
export default defineConfig( {
    base: "./", // 相对路径，支持 file:// 协议加载
    define: {
        __VUE_OPTIONS_API__: true,
        __VUE_PROD_DEVTOOLS__: false,
        __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: false,
    },
    plugins: [
        UnoCss(),
        vue(),
        AutoImport( {
            dts: "src/typing/auto-imports.d.ts",
            vueTemplate: true,
            imports: [
                "vue", "vue-router"
            ],
            dirs: [
                "./src/stores", "./src/utils"
            ],
            eslintrc: {
                enabled: true,
            },
        } ),
    ],
    resolve: {
        alias: {
            "@": fileURLToPath( new URL( "./src", import.meta.url ) )
        }
    },
} );
