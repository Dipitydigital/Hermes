const { Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
        Header, Footer, AlignmentType, PageOrientation, LevelFormat,
        HeadingLevel, BorderStyle, WidthType, ShadingType, VerticalAlign,
        PageNumber, PageBreak, TableOfContents } = require('docx');
const fs = require('fs');

// Professional borders
const tableBorder = { style: BorderStyle.SINGLE, size: 1, color: "CCCCCC" };
const cellBorders = { top: tableBorder, bottom: tableBorder, left: tableBorder, right: tableBorder };

// Create document
const doc = new Document({
  styles: {
    default: { document: { run: { font: "Arial", size: 22 } } }, // 11pt default
    paragraphStyles: [
      { id: "Title", name: "Title", basedOn: "Normal",
        run: { size: 56, bold: true, color: "1a365d", font: "Arial" },
        paragraph: { spacing: { before: 0, after: 200 }, alignment: AlignmentType.CENTER } },
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 36, bold: true, color: "1a365d", font: "Arial" },
        paragraph: { spacing: { before: 400, after: 200 }, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 28, bold: true, color: "2c5282", font: "Arial" },
        paragraph: { spacing: { before: 300, after: 150 }, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 24, bold: true, color: "3182ce", font: "Arial" },
        paragraph: { spacing: { before: 200, after: 100 }, outlineLevel: 2 } },
    ]
  },
  numbering: {
    config: [
      { reference: "bullet-list",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "exec-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "features-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "arch-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "strategy-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "risk-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "chronos-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "dashboard-bullets",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "numbered-phases",
        levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
    ]
  },
  sections: [{
    properties: {
      page: { margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } }
    },
    headers: {
      default: new Header({ children: [new Paragraph({
        alignment: AlignmentType.RIGHT,
        children: [new TextRun({ text: "HERMES + CHRONOS | Product Documentation", italics: true, size: 18, color: "666666" })]
      })] })
    },
    footers: {
      default: new Footer({ children: [new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: "Page ", size: 18 }), new TextRun({ children: [PageNumber.CURRENT], size: 18 }), new TextRun({ text: " of ", size: 18 }), new TextRun({ children: [PageNumber.TOTAL_PAGES], size: 18 })]
      })] })
    },
    children: [
      // Title Page
      new Paragraph({ spacing: { before: 2000 } }),
      new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun("HERMES + CHRONOS")] }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { after: 400 },
        children: [new TextRun({ text: "Autonomous AI Trading System", size: 32, color: "4a5568" })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { after: 200 },
        children: [new TextRun({ text: "Product Documentation v1.0", size: 24, color: "718096" })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: "March 2026", size: 24, color: "718096" })]
      }),
      new Paragraph({ spacing: { before: 2000 } }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: "Kalshi Prediction Market Trading Bot", size: 24, italics: true, color: "4a5568" })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: 100 },
        children: [new TextRun({ text: "High-Frequency Crypto Markets & Timezone Arbitrage", size: 22, color: "718096" })]
      }),

      // Page break before TOC
      new Paragraph({ children: [new PageBreak()] }),

      // Table of Contents
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("Table of Contents")] }),
      new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-3" }),

      // Page break before content
      new Paragraph({ children: [new PageBreak()] }),

      // Executive Summary
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("1. Executive Summary")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Hermes + Chronos is an autonomous AI-powered trading system designed for the Kalshi prediction market platform. The system combines high-frequency trading on short-term crypto markets with timezone-based news arbitrage to capture alpha from information asymmetries across global markets.")]
      }),
      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Key Capabilities")] }),
      new Paragraph({ numbering: { reference: "exec-bullets", level: 0 },
        children: [new TextRun({ text: "Automated trading ", bold: true }), new TextRun("on Kalshi 15-minute cryptocurrency markets (BTC, ETH, SOL, DOGE)")] }),
      new Paragraph({ numbering: { reference: "exec-bullets", level: 0 },
        children: [new TextRun({ text: "Edge-based position sizing ", bold: true }), new TextRun("using Kelly Criterion for optimal capital allocation")] }),
      new Paragraph({ numbering: { reference: "exec-bullets", level: 0 },
        children: [new TextRun({ text: "Multi-layer risk management ", bold: true }), new TextRun("with circuit breakers, drawdown limits, and phase-based position sizing")] }),
      new Paragraph({ numbering: { reference: "exec-bullets", level: 0 },
        children: [new TextRun({ text: "Timezone arbitrage ", bold: true }), new TextRun("via Chronos integration for cross-regional news analysis")] }),
      new Paragraph({ numbering: { reference: "exec-bullets", level: 0 },
        children: [new TextRun({ text: "Real-time dashboard ", bold: true }), new TextRun("with portfolio tracking, signal feeds, and performance analytics")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Target Markets")] }),
      new Table({
        columnWidths: [3120, 3120, 3120],
        rows: [
          new TableRow({
            tableHeader: true,
            children: [
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                shading: { fill: "1a365d", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Market Type", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                shading: { fill: "1a365d", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Trading Frequency", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                shading: { fill: "1a365d", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Opportunities/Day", bold: true, color: "FFFFFF" })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("15-Min Crypto (KXBTC15M)")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Every 15 minutes")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("96 per asset")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("News-Driven Events")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Real-time via Chronos")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Variable (10-50)")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Economic Indicators")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Scheduled releases")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("5-15")] })] }),
            ]
          }),
        ]
      }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // System Architecture
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("2. System Architecture")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("The Hermes + Chronos system follows a modular architecture with clear separation of concerns between data collection, analysis, execution, and risk management.")]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Core Components")] }),
      new Table({
        columnWidths: [2340, 7020],
        rows: [
          new TableRow({
            tableHeader: true,
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ children: [new TextRun({ text: "Component", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ children: [new TextRun({ text: "Description", bold: true, color: "FFFFFF" })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "KalshiClient", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Core API client with RSA-PSS authentication. Handles market data fetching, order placement, position tracking, and balance queries.")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "BaseStrategy", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Abstract base class for trading strategies. Provides scan() and execute() interfaces with standardized signal generation.")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "RiskManager", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Position sizing, exposure limits, and risk validation. Implements Kelly Criterion with configurable fraction.")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "PhaseManager", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Bankroll-based phase management (Aggressive/Growth/Sustain). Adjusts position sizing and signal filtering based on capital tier.")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "ChronosFeedManager", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Timezone-prioritized news aggregation from Japan, Australia, Middle East, and Europe. RSS + Twitter filtered streams.")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "TieredNLPPipeline", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Three-tier Claude AI classification: Haiku (screening) → Sonnet (classification) → Sonnet + markets (trade signals).")] })] }),
            ]
          }),
        ]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Data Flow")] }),
      new Paragraph({ numbering: { reference: "arch-bullets", level: 0 },
        children: [new TextRun({ text: "Market Data: ", bold: true }), new TextRun("Kalshi API → Market Parser → Strategy Scanner → Signal Generator")] }),
      new Paragraph({ numbering: { reference: "arch-bullets", level: 0 },
        children: [new TextRun({ text: "News Data: ", bold: true }), new TextRun("RSS/Twitter → ChronosFeedManager → EventClusterEngine → TieredNLPPipeline → Signal Generator")] }),
      new Paragraph({ numbering: { reference: "arch-bullets", level: 0 },
        children: [new TextRun({ text: "Execution: ", bold: true }), new TextRun("Signal → RiskManager validation → PhaseManager sizing → KalshiClient order → Position Tracking")] }),
      new Paragraph({ numbering: { reference: "arch-bullets", level: 0 },
        children: [new TextRun({ text: "Monitoring: ", bold: true }), new TextRun("All events → SQLite/Supabase → FastAPI → React Dashboard")] }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Trading Strategies
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("3. Trading Strategies")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("3.1 Safe Compounder (Primary)")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("The Safe Compounder strategy focuses on high-probability, low-risk trades by betting on near-certain outcomes. This is the primary strategy for capital preservation and steady growth.")]
      }),
      new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun("Entry Criteria")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "NO-side only: ", bold: true }), new TextRun("Focus on outcomes likely NOT to happen")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "High probability: ", bold: true }), new TextRun("Expected value ≥ 95¢ (95%+ probability of winning)")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Edge requirement: ", bold: true }), new TextRun("True probability - market price > 5¢")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Minimum price: ", bold: true }), new TextRun("NO ask > 80¢ (avoid illiquid markets)")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Category filter: ", bold: true }), new TextRun("Skip sports, entertainment, and mention-based markets (unpredictable)")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun("Position Sizing")] }),
      new Paragraph({
        spacing: { after: 100 },
        children: [new TextRun("Uses Kelly Criterion with configurable fraction (default 0.5x for half-Kelly):")]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: 100, after: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "f = (p × b - q) / b", italics: true, size: 24 })]
      }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Where: f = fraction of bankroll, p = win probability, q = 1-p, b = net odds")]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("3.2 Trend Follower (Secondary)")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("For high-frequency crypto markets (15-minute intervals), the system follows strong market consensus rather than betting against it.")]
      }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Direction: ", bold: true }), new TextRun("Bet WITH market consensus (>75% probability favorites)")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Position size: ", bold: true }), new TextRun("Max 5% of bankroll per trade")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Time filter: ", bold: true }), new TextRun("Minimum 2 minutes before market close")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Assets: ", bold: true }), new TextRun("KXBTC15M, KXETH15M, KXSOL15M, KXDOGE15M")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("3.3 Chronos Event Trading")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Timezone-based news arbitrage that captures information asymmetries from global news releases before they are reflected in US market prices.")]
      }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Signal classification: ", bold: true }), new TextRun("CONFIRMED, HIGHLY_LIKELY, POSSIBLE, SPECULATIVE")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Source clustering: ", bold: true }), new TextRun("Require 3+ independent sources across 2+ regions")] }),
      new Paragraph({ numbering: { reference: "strategy-bullets", level: 0 },
        children: [new TextRun({ text: "Market matching: ", bold: true }), new TextRun("Entity extraction + TF-IDF similarity to active Kalshi markets")] }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Risk Management
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("4. Risk Management")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("4.1 Phase-Based Position Limits")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("The system adjusts risk parameters based on current bankroll size, using three phases:")]
      }),

      new Table({
        columnWidths: [1560, 1560, 1560, 1560, 1560, 1560],
        rows: [
          new TableRow({
            tableHeader: true,
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Phase", bold: true, color: "FFFFFF", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Bankroll", bold: true, color: "FFFFFF", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Max Position", bold: true, color: "FFFFFF", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Kelly %", bold: true, color: "FFFFFF", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Signals", bold: true, color: "FFFFFF", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Daily Loss", bold: true, color: "FFFFFF", size: 18 })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "fef3c7", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "AGGRESSIVE", bold: true, size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "$50-$500", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "40%", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "50%", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "CONFIRMED", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "50%", size: 18 })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "d1fae5", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "GROWTH", bold: true, size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "$500-$5K", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "20%", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "35%", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "+HIGHLY_LIKELY", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "20%", size: 18 })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "dbeafe", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "SUSTAIN", bold: true, size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "$5K+", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "10%", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "25%", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "All", size: 18 })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "10%", size: 18 })] })] }),
            ]
          }),
        ]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("4.2 Circuit Breakers")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Automated safety mechanisms that pause or halt trading when risk thresholds are exceeded:")]
      }),
      new Paragraph({ numbering: { reference: "risk-bullets", level: 0 },
        children: [new TextRun({ text: "Daily Loss: ", bold: true }), new TextRun("Phase-specific daily loss limit triggers full trading halt")] }),
      new Paragraph({ numbering: { reference: "risk-bullets", level: 0 },
        children: [new TextRun({ text: "Consecutive Loss: ", bold: true }), new TextRun("3 consecutive losses triggers 2-hour pause")] }),
      new Paragraph({ numbering: { reference: "risk-bullets", level: 0 },
        children: [new TextRun({ text: "Drawdown: ", bold: true }), new TextRun("30% drawdown from peak triggers full stop until manual reset")] }),
      new Paragraph({ numbering: { reference: "risk-bullets", level: 0 },
        children: [new TextRun({ text: "Velocity Spike: ", bold: true }), new TextRun(">50 news articles/minute triggers 5-minute news processing pause")] }),
      new Paragraph({ numbering: { reference: "risk-bullets", level: 0 },
        children: [new TextRun({ text: "Win Rate: ", bold: true }), new TextRun("Rolling 20-trade win rate <40% triggers 50% position size reduction")] }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Chronos Integration
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("5. Chronos Timezone Arbitrage")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Chronos is a timezone-based news arbitrage system that captures alpha from information asymmetries. News breaks in Asia/Pacific/Europe before US markets fully react, providing a window for informed positioning.")]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("5.1 Regional Feed Priority")] }),
      new Table({
        columnWidths: [1560, 1560, 3120, 3120],
        rows: [
          new TableRow({
            tableHeader: true,
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Region", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Offset", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Priority Feeds", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Key Events", bold: true, color: "FFFFFF" })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "Japan", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("+14hrs")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("NHK, Nikkei, Kyodo, BOJ")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("BOJ decisions, Tankan, Trade data")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "Australia", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("+15-16hrs")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("ABC, RBA, SMH")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("RBA rates, Employment, China proxies")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "Middle East", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("+8-9hrs")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Al Jazeera, Reuters ME, OPEC")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("OPEC decisions, Oil supply, Conflicts")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "Europe", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 1560, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("+5-7hrs")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("BBC, Reuters, ECB, FT")] })] }),
              new TableCell({ borders: cellBorders, width: { size: 3120, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("ECB rates, PMI, Political events")] })] }),
            ]
          }),
        ]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("5.2 NLP Classification Pipeline")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Three-tier AI classification using Claude models for cost-effective news filtering:")]
      }),

      new Paragraph({ numbering: { reference: "numbered-phases", level: 0 },
        children: [new TextRun({ text: "Tier 1 (Haiku): ", bold: true }), new TextRun("Title-only screening. Market relevance score 0-1. Pass to Tier 2 if score > 0.5")] }),
      new Paragraph({ numbering: { reference: "numbered-phases", level: 0 },
        children: [new TextRun({ text: "Tier 2 (Sonnet): ", bold: true }), new TextRun("Full classification: eventType, outcomeStatus, confidence, entities, urgency. Pass to Tier 3 if CONFIRMED or HIGHLY_LIKELY")] }),
      new Paragraph({ numbering: { reference: "numbered-phases", level: 0 },
        children: [new TextRun({ text: "Tier 3 (Sonnet + Markets): ", bold: true }), new TextRun("Match to active Kalshi markets using entity extraction + TF-IDF similarity. Generate TradeSignal with delta and confidence")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("5.3 Event Clustering")] }),
      new Paragraph({
        spacing: { after: 100 },
        children: [new TextRun("The EventClusterEngine groups related articles across sources to identify high-confidence events:")]
      }),
      new Paragraph({ numbering: { reference: "chronos-bullets", level: 0 },
        children: [new TextRun({ text: "Deduplication: ", bold: true }), new TextRun("URL hash + Jaccard similarity (>0.7 threshold)")] }),
      new Paragraph({ numbering: { reference: "chronos-bullets", level: 0 },
        children: [new TextRun({ text: "Clustering: ", bold: true }), new TextRun("Entity overlap + temporal proximity (<30 minutes)")] }),
      new Paragraph({ numbering: { reference: "chronos-bullets", level: 0 },
        children: [new TextRun({ text: "Convergence score: ", bold: true }), new TextRun("Weight by source count and regional diversity")] }),
      new Paragraph({ numbering: { reference: "chronos-bullets", level: 0 },
        children: [new TextRun({ text: "Escalation: ", bold: true }), new TextRun("Cluster with 3+ sources across 2+ regions triggers Tier 2 classification")] }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Dashboard
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("6. Dashboard & Monitoring")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Real-time monitoring dashboard built with FastAPI backend and React frontend, providing visibility into system state and trading performance.")]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("6.1 Portfolio View")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Real-time P&L chart: ", bold: true }), new TextRun("Live equity curve with WebSocket updates")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Phase indicator: ", bold: true }), new TextRun("Current phase with progress bar to next phase")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Position summary: ", bold: true }), new TextRun("Active positions with entry price, current value, and unrealized P&L")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Performance metrics: ", bold: true }), new TextRun("Win rate, average profit/loss, Sharpe ratio, max drawdown")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("6.2 Signal Feed")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Live signal stream: ", bold: true }), new TextRun("Real-time display of incoming trading signals")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Signal classification: ", bold: true }), new TextRun("Visual indicators for CONFIRMED, HIGHLY_LIKELY, etc.")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Source attribution: ", bold: true }), new TextRun("Regional source breakdown for Chronos signals")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Execution status: ", bold: true }), new TextRun("Signal → order → fill tracking")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("6.3 Risk Panel")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Circuit breaker status: ", bold: true }), new TextRun("Green/yellow/red indicators for each breaker")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Daily loss gauge: ", bold: true }), new TextRun("Visual progress toward daily limit")] }),
      new Paragraph({ numbering: { reference: "dashboard-bullets", level: 0 },
        children: [new TextRun({ text: "Exposure breakdown: ", bold: true }), new TextRun("By market type, asset, and strategy")] }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Database
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("7. Database Architecture")] }),
      new Paragraph({
        spacing: { after: 200 },
        children: [new TextRun("Dual-write architecture using local SQLite for speed and Supabase (PostgreSQL) for persistence and dashboard access.")]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Core Tables")] }),
      new Table({
        columnWidths: [2340, 7020],
        rows: [
          new TableRow({
            tableHeader: true,
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ children: [new TextRun({ text: "Table", bold: true, color: "FFFFFF" })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                shading: { fill: "2c5282", type: ShadingType.CLEAR },
                children: [new Paragraph({ children: [new TextRun({ text: "Purpose", bold: true, color: "FFFFFF" })] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "raw_articles", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Stores fetched news articles with URL hash, source, region, and Tier 1 score")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "event_clusters", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Grouped events with source count, regions, convergence score, and entities")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "signal_classifications", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("NLP classification results: event type, outcome status, confidence, matched market")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "portfolio_snapshots", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Point-in-time portfolio value, phase, open positions, and daily P&L")] })] }),
            ]
          }),
          new TableRow({
            children: [
              new TableCell({ borders: cellBorders, width: { size: 2340, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun({ text: "phase_transitions", bold: true })] })] }),
              new TableCell({ borders: cellBorders, width: { size: 7020, type: WidthType.DXA },
                children: [new Paragraph({ children: [new TextRun("Audit log of phase changes with from/to phase, bankroll, and reason")] })] }),
            ]
          }),
        ]
      }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Configuration
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("8. Configuration & Deployment")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("8.1 Environment Variables")] }),
      new Paragraph({
        spacing: { after: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "# Kalshi API", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "KALSHI_API_KEY=<your-api-key>", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "KALSHI_PRIVATE_KEY_PATH=<path-to-private-key.pem>", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "KALSHI_ENV=live  # or demo", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        spacing: { before: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "# Chronos", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "CHRONOS_ENABLED=true", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "ANTHROPIC_API_KEY=<your-claude-api-key>", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "TWITTER_BEARER_TOKEN=<your-twitter-token>", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        spacing: { before: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "# Supabase", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "SUPABASE_URL=https://your-project.supabase.co", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "SUPABASE_KEY=<your-anon-key>", font: "Courier New", size: 20 })]
      }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("8.2 Running the Bot")] }),
      new Paragraph({
        spacing: { after: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "# Paper trading mode", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "python main.py --mode paper --chronos --budget 50", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        spacing: { before: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "# Live trading mode", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "python main.py --mode live --chronos", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        spacing: { before: 100 },
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "# Start dashboard", font: "Courier New", size: 20 })]
      }),
      new Paragraph({
        shading: { fill: "f7fafc", type: ShadingType.CLEAR },
        children: [new TextRun({ text: "python -m dashboard.api.main", font: "Courier New", size: 20 })]
      }),

      // Page break
      new Paragraph({ children: [new PageBreak()] }),

      // Roadmap
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("9. Development Roadmap")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Phase 1: Foundation (Complete)")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("KalshiClient with RSA-PSS authentication")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("BaseStrategy and RiskManager abstractions")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("15-minute crypto market discovery (KXBTC15M, KXETH15M, KXSOL15M, KXDOGE15M)")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Order placement and position tracking")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Phase 2: Strategy Refinement (In Progress)")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Safe Compounder strategy implementation")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Kelly Criterion position sizing")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Market confidence scoring")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Category filtering (skip sports/entertainment)")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Phase 3: Chronos Integration (Planned)")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("ChronosFeedManager with regional feed configuration")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Twitter API v2 filtered stream integration")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("EventClusterEngine for cross-source correlation")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("TieredNLPPipeline (Haiku → Sonnet → Trade signals)")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("Phase 4: Dashboard & Monitoring (Planned)")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("FastAPI backend with WebSocket support")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("React frontend with real-time portfolio tracking")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Supabase integration for persistent storage")] }),
      new Paragraph({ numbering: { reference: "bullet-list", level: 0 },
        children: [new TextRun("Phase indicator and circuit breaker status")] }),

      // Final spacing
      new Paragraph({ spacing: { before: 400 } }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: "— End of Document —", italics: true, color: "718096" })]
      }),
    ]
  }]
});

// Generate and save document
Packer.toBuffer(doc).then(buffer => {
  fs.writeFileSync("/home/von_druitt/projects/Black Market/docs/Hermes_Chronos_Product_Doc.docx", buffer);
  console.log("Document created: Hermes_Chronos_Product_Doc.docx");
});
