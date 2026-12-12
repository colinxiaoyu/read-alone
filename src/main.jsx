import React from 'react';
import { createRoot } from 'react-dom/client';
import ReadingApp from './ReadingApp.jsx';
import './styles.css';

createRoot(document.getElementById('root')).render(<React.StrictMode><ReadingApp /></React.StrictMode>);
