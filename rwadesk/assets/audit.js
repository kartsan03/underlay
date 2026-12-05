(() => {
  const table = document.getElementById('audit-table');
  if (!table) return;
  for (const button of table.querySelectorAll('button[data-column]')) {
    let ascending = false;
    button.addEventListener('click', () => {
      ascending = !ascending;
      for (const th of table.querySelectorAll('th')) th.removeAttribute('aria-sort');
      button.parentElement.setAttribute('aria-sort', ascending ? 'ascending' : 'descending');
      const index = Number(button.getAttribute('data-column')), numeric = button.getAttribute('data-numeric') === 'true';
      const rows = Array.from(table.tBodies[0].rows);
      rows.sort((a,b) => {
        const av=a.cells[index].getAttribute('data-value'), bv=b.cells[index].getAttribute('data-value');
        if (!av || !bv) return !av - !bv;
        return (numeric ? Number(av)-Number(bv) : av.localeCompare(bv)) * (ascending ? 1 : -1);
      });
      table.tBodies[0].append(...rows);
    });
  }
})();
