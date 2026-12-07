/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        pine: {
          950: "#071712",
          900: "#0c2119",
          850: "#102920",
          800: "#153629",
          700: "#1d4a39",
        },
      },
    },
  },
  plugins: [],
};
