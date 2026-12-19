export default defineAppConfig({
  ui: {
    colors: { primary: 'gold', neutral: 'stone' },
    // a button looks like one unless it asks for variant="link": the edge is Outline, 3:1 and more on the page
    button: {
      compoundVariants: [{ color: 'neutral', variant: 'outline', class: 'ring-(--color-outline)' }],
      defaultVariants: { color: 'neutral', variant: 'outline' },
    },
  },
})
