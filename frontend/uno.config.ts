// uno.config.ts
import { defineConfig } from "unocss";
import { presetMini } from "unocss";
import transformerVariantGroup from '@unocss/transformer-variant-group'
import {
    validateHTMLColorHex,
    validateHTMLColorName,
    validateHTMLColorSpecialName,
    validateHTMLColorRgb,
    validateHTMLColorHsl,
    validateHTMLColorHwb,
    validateHTMLColorLab,
    validateHTMLColorLch
} from "validate-color";


const validateColor = ( color ) =>
{
    // Former validation - source: https://www.regextester.com/103656
    // if (isString(color)) {
    //   const regex = /^#([\da-f]{3}){1,2}$|^#([\da-f]{4}){1,2}$|(rgb|hsl)a?\((\s*-?\d+%?\s*,){2}(\s*-?\d+%?\s*,?\s*\)?)(,\s*(0?\.\d+)?|1|0)?\)$/i;
    //   return color && regex.test(color);
    // }
    // New validation
    if (
        ( color && validateHTMLColorHex( color ) ) ||
        validateHTMLColorName( color ) ||
        validateHTMLColorSpecialName( color ) ||
        validateHTMLColorRgb( color ) ||
        validateHTMLColorHsl( color ) ||
        validateHTMLColorHwb( color ) ||
        validateHTMLColorLab( color ) ||
        validateHTMLColorLch( color )
    )
    {
        return true;
    }
    return false;
};

function add_unit ( value: string, unit: string = "px" ): string
{
    return /\D$/.test( value ) ? value : `${ value }${ unit }`;
}

export default defineConfig( {
    // ...UnoCSS options
    presets: [
        presetMini()
    ],
    transformers: [transformerVariantGroup()],
    rules: [
        [
            /^([wh])-(\S+)$/,
            ( [ , attr, value ] ) =>
            {

                return {
                    [attr === "w" ? "width" : "height"]: add_unit( value )
                };
            }
        ],
        [
            /^lh-(\S+)$/,
            ( [ , value ] ) => ( { "line-height": add_unit( value ) } )
        ],
        [
            /^br-(\S+)$/,
            ( [ , value ] ) => ( { "border-radius": add_unit( value ) } )
        ],
        [
            /^([mp])([tblrxy]?)-(\S+)$/,
            ( [ , attr, dir, vstr ] ) =>
            {

                let attr_name = attr === "m" ? "margin" : "padding";
                if ( vstr.includes( "-" ) )
                {
                    return { [attr_name]: vstr.split( "-" ).map( i => add_unit( i ) ).join( " " ) };
                }

                const dir_map = {
                    t: "top",
                    b: "bottom",
                    l: "left",
                    r: "right",
                    x: "left",
                    y: "top"
                };

                if ( dir )
                {
                    attr_name = dir ? `${ attr_name }-${ dir_map[dir] }` : attr_name;
                    return { [attr_name]: add_unit( vstr ) };
                }
                const value_arr = vstr.split( /[._]/ );
                const final_value = value_arr.reduce(
                    ( memo, v ) => `${ memo }${ add_unit( v ) }`,
                    ""
                );
                return { [attr_name]: final_value };

            }
        ],
        [
            /^[ft]-(\S+)$/,
            ( [ , font_content ] ) =>
            {

                font_content = font_content.trim();

                if ( validateColor( font_content ) )
                {
                    // 验证如果是颜色值那么设置color样式
                    return { color: font_content };
                }

                if ( [ "start", "end", "left", "right", "center", "justify", "match-parent", "justify-all" ].includes(
                    font_content ) )
                {
                    return { "text-align": font_content };
                }

                if ( [ "capitalize", "uppercase", "lowercase", "full-width" ].includes( font_content ) )
                {
                    return { "text-transform": font_content };
                }

                if ( [ "keep-all", "break-all", "break-word" ].includes( font_content ) )
                {
                    return { "word-break": font_content };
                }


                if ( [ "pre", "nowrap", "pre-wrap", "pre-line" ].includes( font_content ) )
                {
                    return { "white-space": font_content };
                }

                if ( [ "none", "underline", "overline", "line-through", "blink" ].includes( font_content ) )
                {
                    return { "text-decoration": font_content };
                }

                if ( /^lh-\d+\D*$/.test( font_content ) )
                {
                    return { "line-height": add_unit( font_content.slice( 3 ) ) };
                }

                if ( /^al-(auto|start|end|left|right|center|justify)$/.test( font_content ) )
                {
                    return { "text-align-last": font_content.slice( 3 ) };
                }

                if ( [ "bold", "bolder", "lighter", "400", "500", "600", "700", "800" ].includes( font_content ) )
                {
                    return { "font-weight": font_content };
                }
                if ( [ "italic", "oblique", "normal" ].includes( font_content ) )
                {
                    return { "font-style": font_content };
                }
                if ( /^\d.*\D$/.test( font_content ) )
                {
                    return { "font-size": font_content };
                }
                if ( /^\d+$/.test( font_content ) )
                {
                    return { "font-size": add_unit( font_content ) };
                }

                if ( font_content === "underline" )
                {
                    return { "text-decoration-line": font_content };
                }

                return { "font-family": font_content };
            }
        ],
        [
            /^f(s,w,st,f)-(\S+)$/,
            ( [ , attr, value ] ) =>
            {
                const key_map = {
                    "s": "font-size",
                    "w": "font-weight",
                    "st": "font-style",
                    "f": "font-family"
                };
                return { [key_map[attr]]: value };
            }
        ],
        [
            /^c-(\S+)$/,
            ( [ , color ] ) => ( { color } )
        ],
        [
            /^bg-(\S+)$/,
            ( [ , bg_str ] ) =>
            {
                return ( { background: bg_str } );
            }
        ],
        [
            /^b-(\S+)$/,
            ( [ , border_value ] ) =>
            {
                let dir = ""
                const dir_map = {
                    "b-": "bottom-",
                    "t-": "top-",
                    "l-": "left-",
                    "r-": "right-"
                }
                if(border_value.slice(0,2) in dir_map){
                    dir = dir_map[border_value.slice(0,2)]
                    border_value = border_value.slice(2)
                }
                let border_sv = [];
                if ( border_value.includes( "-" ) )
                {
                    border_sv = border_value.split( "-" );
                }
                else
                {
                    border_sv = [ border_value ];
                }
                const border_values = [];

                border_sv.forEach( v =>
                {
                    if ( [
                        "none", "hidden", "dotted", "dashed", "solid", "double", "groove", "ridge", "inset", "outset"
                    ].includes( v ) )
                    {
                        return border_values.push( {  [`border-${dir}style`]: v } );
                    }

                    if ( validateColor( v ) )
                    {
                        return border_values.push( { [`border-${dir}color`]: v } );
                    }
                    if ( /^r\d+\S*$/.test( v ) )
                    {
                        return border_values.push( { [`border-${dir}radius`]: add_unit( v.slice( 1 ) ) } );
                    }
                    if ( /\d+\S*$/.test( v ) )
                    {
                        return border_values.push( { [`border-${dir}width`]: add_unit( v ) } );
                    }
                } );

                return Object.assign( {}, ...border_values );


            }
        ]
    ],
    variants: []

} );
